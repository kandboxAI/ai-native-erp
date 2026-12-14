import { useRouter } from "vue-router";
import { useMultiTagsStoreHook } from "@/store/modules/multiTags";

const studentListBase = () => "/students/list";

function profileRoute(id: string) {
  const base = studentListBase();
  return `${base}/profile/${id}`;
}

function portraitRoute(id: string) {
  return `/students/list/portrait/${id}`;
}

function profileRouteName() {
  return "StuProfile";
}

export function useStudentNavigation() {
  const router = useRouter();

  async function openStudentProfile(
    row: {
      id?: string;
      name?: string;
      student_id?: string;
      student?: string;
      student_name?: string;
    },
    tab?: string
  ) {
    const id = row.student_id || row.student || row.id || row.name;
    if (!id) return;
    const path = profileRoute(id);
    const query = tab ? { tab } : {};
    const failure = await router.push({
      name: profileRouteName(),
      params: { id },
      query
    });
    if (failure || router.currentRoute.value.path !== path) return;
    useMultiTagsStoreHook().handleTags("push", {
      path,
      name: profileRouteName(),
      params: { id },
      query,
      meta: {
        title: row.student_name || "学生档案",
        activePath: studentListBase()
      }
    });
  }

  async function openStudentPortrait(row: {
    id?: string;
    name?: string;
    student_id?: string;
    student?: string;
    student_name?: string;
  }) {
    const id = row.student_id || row.student || row.id || row.name;
    if (!id) return;
    const path = portraitRoute(id);
    const failure = await router.push({ name: "StuPortrait", params: { id } });
    if (failure || router.currentRoute.value.path !== path) return;
    useMultiTagsStoreHook().handleTags("push", {
      path,
      name: "StuPortrait",
      params: { id },
      meta: {
        title: `${row.student_name || "学生"}画像`,
        activePath: studentListBase()
      }
    });
  }

  return { openStudentProfile, openStudentPortrait };
}
