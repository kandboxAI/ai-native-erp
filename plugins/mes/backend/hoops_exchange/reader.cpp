// One model per process. The SDK, configured header and executable stay outside the ERP package.
#define INITIALIZE_A3D_API
#include <A3DSDKIncludes.h>
#include <hoops_license.h>
#include <algorithm>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <string>

namespace {
enum Failure { sdk = 2, read_error, topology, units, geometry, mesh_error, output_error };
void check(A3DStatus status, Failure code = sdk) {
    if (status != A3D_SUCCESS) {
        std::cerr << "Exchange status " << static_cast<int>(status) << '\n';
        throw code;
    }
}

A3DEEntityType typeOf(const A3DEntity* entity) {
    A3DEEntityType type = kA3DTypeUnknown;
    check(A3DEntityGetType(entity, &type));
    return type;
}

struct Part {
    A3DRiBrepModel* solid = nullptr;
    A3DTreeNode* node = nullptr;
    std::string material;
    double density = 0;
    unsigned visited = 0;

    void visit(A3DTree* tree, A3DTreeNode* current, unsigned depth = 0) {
        if (depth > 128 || ++visited > 50000) throw topology;
        A3DEntity* entity = nullptr;
        if (A3DTreeNodeGetEntity(current, &entity) == A3D_SUCCESS && entity) {
            auto type = typeOf(entity);
            if (type == kA3DTypeRiBrepModel) {
                if (solid) throw topology;
                solid = entity;
                node = current;
            }
            if (type == kA3DTypeRiPolyBrepModel) throw topology;
            if (type == kA3DTypeAsmProductOccurrence || type == kA3DTypeAsmPartDefinition ||
                type == kA3DTypeRiBrepModel) {
                auto data = A3D_MAKE_DATA(A3DMiscMaterialPropertiesData);
                if (A3DMiscGetMaterialProperties(entity, &data) == A3D_SUCCESS) {
                    if (data.m_pcMaterialName && *data.m_pcMaterialName) material = data.m_pcMaterialName;
                    if (data.m_dDensity > 0) density = data.m_dDensity;
                    A3DMiscGetMaterialProperties(nullptr, &data);
                }
            }
        }
        A3DUns32 count = 0;
        A3DTreeNode** children = nullptr;
        check(A3DTreeNodeGetChildren(tree, current, &count, &children));
        for (unsigned i = 0; i < count; ++i) visit(tree, children[i], depth + 1);
        A3DTreeNodeGetChildren(nullptr, nullptr, &count, &children);
    }
};

// The mesh uses representation coordinates. Only uniform scale and rigid transforms
// preserve the analytical surface types used by the quoting UI.
struct Frame {
    A3DVector3dData x{}, y{}, z{}, origin{};
    double scale;
    bool mirrored = false;

    explicit Frame(A3DTreeNode* node, double unit) : scale(unit) {
        x.m_dX = y.m_dY = z.m_dZ = 1;
        A3DMiscTransformation* transform = nullptr;
        check(A3DTreeNodeGetNetTransformation(node, &transform), units);
        if (!transform) return;
        if (typeOf(transform) != kA3DTypeMiscCartesianTransformation) throw units;
        auto t = A3D_MAKE_DATA(A3DMiscCartesianTransformationData);
        check(A3DMiscCartesianTransformationGet(transform, &t), units);
        const auto flags = t.m_ucBehaviour;
        if (flags & kA3DTransformationNonUniformScale) throw units;
        if (flags & kA3DTransformationScale) scale *= t.m_sScale.m_dX;
        if (!(scale > 0)) throw units;
        if (flags & kA3DTransformationRotate) { x = t.m_sXVector; y = t.m_sYVector; }
        mirrored = (flags & kA3DTransformationMirror) != 0;
        double sign = mirrored ? -1 : 1;
        z.m_dX = sign * (x.m_dY*y.m_dZ - x.m_dZ*y.m_dY);
        z.m_dY = sign * (x.m_dZ*y.m_dX - x.m_dX*y.m_dZ);
        z.m_dZ = sign * (x.m_dX*y.m_dY - x.m_dY*y.m_dX);
        // Preview is centered by the client. Translation has no effect on extents.
        A3DMiscCartesianTransformationGet(nullptr, &t);
    }

    void rotate(double a, double b, double c, double* out) const {
        out[0] = a*x.m_dX + b*y.m_dX + c*z.m_dX;
        out[1] = a*x.m_dY + b*y.m_dY + c*z.m_dY;
        out[2] = a*x.m_dZ + b*y.m_dZ + c*z.m_dZ;
    }
};

void surface(std::ostream& out, A3DTopoFace* face, const Frame& frame, double radiusScale) {
    auto data = A3D_MAKE_DATA(A3DTopoFaceData);
    check(A3DTopoFaceGet(face, &data), topology);
    auto s = data.m_pSurface;
    switch (typeOf(s)) {
        case kA3DTypeSurfPlane: out << "\"plane\""; break;
        case kA3DTypeSurfCylinder: {
            auto d = A3D_MAKE_DATA(A3DSurfCylinderData);
            check(A3DSurfCylinderGet(s, &d));
            auto x = d.m_sTrsf.m_sXVector, y = d.m_sTrsf.m_sYVector;
            double axis[3];
            frame.rotate(x.m_dY*y.m_dZ-x.m_dZ*y.m_dY, x.m_dZ*y.m_dX-x.m_dX*y.m_dZ,
                         x.m_dX*y.m_dY-x.m_dY*y.m_dX, axis);
            out << "\"cylinder\"," << 2*d.m_dRadius*radiusScale << ',' << axis[0] << ',' << axis[1] << ',' << axis[2];
            A3DSurfCylinderGet(nullptr, &d);
            break;
        }
        case kA3DTypeSurfCone: {
            auto d = A3D_MAKE_DATA(A3DSurfConeData);
            check(A3DSurfConeGet(s, &d));
            out << "\"cone\"," << std::abs(d.m_dSemiAngle);
            A3DSurfConeGet(nullptr, &d);
            break;
        }
        case kA3DTypeSurfTorus: {
            auto d = A3D_MAKE_DATA(A3DSurfTorusData);
            check(A3DSurfTorusGet(s, &d));
            out << "\"torus\"," << d.m_dMajorRadius*radiusScale << ',' << d.m_dMinorRadius*radiusScale;
            A3DSurfTorusGet(nullptr, &d);
            break;
        }
        default: out << "\"other\"";
    }
    A3DTopoFaceGet(nullptr, &data);
}

void extract(A3DAsmModelFile* model, const Part& part, const std::filesystem::path& output) {
    if (!part.solid) throw topology;
    auto ri = A3D_MAKE_DATA(A3DRiBrepModelData);
    check(A3DRiBrepModelGet(part.solid, &ri), topology);
    if (!ri.m_bSolid || !ri.m_pBrepData) throw topology;
    auto brep = A3D_MAKE_DATA(A3DTopoBrepDataData);
    check(A3DTopoBrepDataGet(ri.m_pBrepData, &brep), topology);
    if (brep.m_uiConnexSize != 1) throw topology;
    auto connex = A3D_MAKE_DATA(A3DTopoConnexData);
    check(A3DTopoConnexGet(brep.m_ppConnexes[0], &connex), topology);
    if (!connex.m_uiShellSize) throw topology;
    for (unsigned i = 0; i < connex.m_uiShellSize; ++i) {
        auto shell = A3D_MAKE_DATA(A3DTopoShellData);
        check(A3DTopoShellGet(connex.m_ppShells[i], &shell), topology);
        if (!shell.m_bClosed || !shell.m_uiFaceSize) throw topology;
        A3DTopoShellGet(nullptr, &shell);
    }
    A3DUns32 count = 0;
    A3DTopoFace** faces = nullptr;
    check(A3DTopoBrepDataGetFaces(ri.m_pBrepData, &count, &faces), topology);
    if (!count || count > 10000) throw topology;
    double unit = 0;
    check(A3DAsmModelFileGetUnit(model, &unit), units);
    if (!(unit > 0)) throw units;
    Frame frame(part.node, unit);
    double radiusScale = frame.scale;
    auto body = A3D_MAKE_DATA(A3DTopoBodyData);
    check(A3DTopoBodyGet(ri.m_pBrepData, &body));
    if (body.m_pContext) {
        auto context = A3D_MAKE_DATA(A3DTopoContextData);
        check(A3DTopoContextGet(body.m_pContext, &context));
        if (context.m_bHaveScale) radiusScale *= context.m_dScale;
        A3DTopoContextGet(nullptr, &context);
    }

    auto props = A3D_MAKE_DATA(A3DPhysicalPropertiesData);
    props.m_bUseGeometryOnRiBRep = A3D_TRUE;
    check(A3DComputeModelFilePhysicalProperties(model, &props), geometry);
    if (!props.m_bVolumeComputed || !(props.m_dVolume > 0) || !(props.m_dSurface > 0)) throw geometry;
    auto mesh = A3D_MAKE_DATA(A3DMeshData);
    check(A3DRiComputeMesh(part.solid, nullptr, &mesh, nullptr), mesh_error);
    if (count != mesh.m_uiFaceSize || !mesh.m_puiTriangleCountPerFace ||
        !mesh.m_puiVertexIndicesPerFace || !mesh.m_pdCoords) throw mesh_error;

    std::ofstream meta(output / "part.json"), xyz(output / "mesh.bin", std::ios::binary);
    meta << std::setprecision(15) << "{\"volume\":" << props.m_dVolume*unit*unit*unit
         << ",\"area\":" << props.m_dSurface*unit*unit << ",\"density\":" << part.density
         << ",\"material\":";
    std::string name = part.material.substr(0, 256);
    for (char& c : name) if (static_cast<unsigned char>(c) < 32) c = ' ';
    meta << std::quoted(name) << ",\"faces\":[";
    unsigned index = 0;
    for (unsigned i = 0; i < count; ++i) {
        const unsigned n = mesh.m_puiTriangleCountPerFace[i];
        if (!n || n > 500000 - index/3) throw mesh_error;
        meta << (i ? ",[" : "[") << n << ',';
        surface(meta, faces[i], frame, radiusScale);
        meta << ']';
        for (unsigned j = 0; j < n; ++j) {
            double tri[9];
            for (unsigned k = 0; k < 3; ++k) {
                auto v = mesh.m_puiVertexIndicesPerFace[index++];
                if (v >= mesh.m_uiCoordSize / 3) throw mesh_error;
                auto p = mesh.m_pdCoords + v*3;
                frame.rotate(p[0]*frame.scale, p[1]*frame.scale, p[2]*frame.scale,
                             tri + 3*(frame.mirrored ? 2-k : k));
            }
            xyz.write(reinterpret_cast<const char*>(tri), sizeof(tri));
        }
    }
    meta << "]}";
    if (!xyz.flush() || !meta.flush()) throw output_error;
    A3DRiComputeMesh(nullptr, nullptr, &mesh, nullptr);
    A3DTopoBrepDataGetFaces(nullptr, &count, &faces);
    A3DTopoBodyGet(nullptr, &body);
    A3DTopoConnexGet(nullptr, &connex);
    A3DTopoBrepDataGet(nullptr, &brep);
    A3DRiBrepModelGet(nullptr, &ri);
}
}  // namespace

#ifdef _WIN32
int wmain(int argc, wchar_t** argv)
#else
int main(int argc, char** argv)
#endif
{
    if (argc != 3 || !A3DSDKLoadLibraryA(EXCHANGE_BIN)) return sdk;
    A3DAsmModelFile* model = nullptr;
    A3DTree* tree = nullptr;
    bool initialized = false;
    int status = 0;
    try {
        check(A3DLicPutUnifiedLicense(HOOPS_LICENSE));
        check(A3DDllInitialize(A3D_DLL_MAJORVERSION, A3D_DLL_MINORVERSION));
        initialized = true;
        auto params = A3D_MAKE_DATA(A3DRWParamsLoadData);
        params.m_sGeneral.m_bReadSolids = A3D_TRUE;
        params.m_sGeneral.m_bReadSurfaces = A3D_TRUE;
        params.m_sGeneral.m_bReadAttributes = A3D_TRUE;
        params.m_sGeneral.m_bReadHiddenObjects = A3D_FALSE;
        params.m_sGeneral.m_bReadPmis = A3D_FALSE;
        params.m_sGeneral.m_bReadWireframes = A3D_FALSE;
        params.m_sGeneral.m_bReadConstructionAndReferences = A3D_FALSE;
        params.m_sGeneral.m_eReadingMode2D3D = kA3DRead_3D;
        params.m_sGeneral.m_eReadGeomTessMode = kA3DReadGeomAndTess;
        params.m_sGeneral.m_eDefaultUnit = kA3DUnitUnknown;
        params.m_sTessellation.m_eTessellationLevelOfDetail = kA3DTessLODHigh;
        params.m_sAssembly.m_bUseRootDirectory = A3D_FALSE;
        params.m_sMultiEntries.m_bLoadDefault = A3D_TRUE;
        const auto file = std::filesystem::path(argv[1]).u8string();
        check(A3DAsmModelFileLoadFromFile(file.c_str(), &params, &model), read_error);
        check(A3DTreeCompute(model, &tree, nullptr));
        A3DTreeNode* root = nullptr;
        check(A3DTreeGetRootNode(tree, &root));
        Part part;
        part.visit(tree, root);
        extract(model, part, argv[2]);
    } catch (Failure code) {
        status = code;
    } catch (...) {
        status = sdk;
    }
    if (tree) A3DTreeCompute(nullptr, &tree, nullptr);
    if (model) A3DAsmModelFileDelete(model);
    if (initialized) A3DDllTerminate();
    A3DSDKUnloadLibrary();
    return status;
}
