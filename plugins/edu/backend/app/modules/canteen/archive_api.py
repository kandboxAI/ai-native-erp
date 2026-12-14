"""菜谱及食材档案批量维护HTTP入口。"""
from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import Response

from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.core.response import success_response
from app.framework.export.attachment_headers import binary_attachment_disposition

from .archive_excel import MAX_FILE_BYTES, build_archive
from .archive_service import archive_service
from .schemas import IngredientProfileListQuery, RecipeListQuery

router = APIRouter()
ingredient_import = require_permissions([
    "canteen_ingredient:list", "canteen_ingredient:create", "canteen_ingredient:update",
])
recipe_import = require_permissions([
    "canteen_recipe:list", "canteen_recipe:create", "canteen_recipe:update",
])


def attachment(content: bytes, filename: str) -> Response:
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": binary_attachment_disposition(filename, ".xlsx")},
    )


async def read_file(file: UploadFile) -> bytes:
    try:
        if not (file.filename or "").lower().endswith(".xlsx"):
            raise AppException("仅支持.xlsx文件")
        content = await file.read(MAX_FILE_BYTES + 1)
        if len(content) > MAX_FILE_BYTES:
            raise AppException("文件不能超过5MB")
        return content
    finally:
        await file.close()


@router.get("/ingredient/archive/template")
async def ingredient_template(_: AuthenticatedUser = Depends(ingredient_import)):
    return attachment(build_archive("ingredient"), "食材营养档案导入模板.xlsx")


@router.get("/recipe/archive/template")
async def recipe_template(user: AuthenticatedUser = Depends(recipe_import)):
    return attachment(await archive_service.recipe_template(user), "菜谱与配方导入模板.xlsx")


@router.get("/ingredient/archive/export")
async def ingredient_export(
    query: IngredientProfileListQuery = Depends(),
    user: AuthenticatedUser = Depends(require_permissions(["canteen_ingredient:list", "canteen_ingredient:export"])),
):
    return attachment(await archive_service.export("ingredient", query, user), "食材营养档案.xlsx")


@router.get("/recipe/archive/export")
async def recipe_export(
    query: RecipeListQuery = Depends(),
    user: AuthenticatedUser = Depends(require_permissions(["canteen_recipe:list", "canteen_recipe:export"])),
):
    return attachment(await archive_service.export("recipe", query, user), "菜谱与配方.xlsx")


@router.post("/ingredient/archive/preview")
async def ingredient_preview(
    file: UploadFile = File(...),
    user: AuthenticatedUser = Depends(ingredient_import),
):
    return success_response(await archive_service.preview("ingredient", await read_file(file), user))


@router.post("/recipe/archive/preview")
async def recipe_preview(
    file: UploadFile = File(...),
    user: AuthenticatedUser = Depends(recipe_import),
):
    return success_response(await archive_service.preview("recipe", await read_file(file), user))


@router.post("/ingredient/archive/confirm")
async def ingredient_confirm(
    file: UploadFile = File(...),
    token: str = Form(..., max_length=4096),
    user: AuthenticatedUser = Depends(ingredient_import),
):
    return success_response(
        await archive_service.confirm("ingredient", await read_file(file), token, user), "导入成功",
    )


@router.post("/recipe/archive/confirm")
async def recipe_confirm(
    file: UploadFile = File(...),
    token: str = Form(..., max_length=4096),
    user: AuthenticatedUser = Depends(recipe_import),
):
    return success_response(
        await archive_service.confirm("recipe", await read_file(file), token, user), "导入成功",
    )
