export type LeaveStudent = {
  student_no: string;
  student_name: string;
  class_name: string;
  photo_url: string;
};

export const leaveStudents: LeaveStudent[] = [
  {
    student_no: "STU20250001",
    student_name: "演示人员42",
    class_name: "计应2501",
    photo_url:
      "https://api.dicebear.com/9.x/notionists/svg?seed=ChenYinuo&backgroundColor=b6e3f4"
  },
  {
    student_no: "STU20250002",
    student_name: "林浩然",
    class_name: "计应2501",
    photo_url:
      "https://api.dicebear.com/9.x/notionists/svg?seed=LinHaoran&backgroundColor=c0aede"
  },
  {
    student_no: "STU20250005",
    student_name: "演示人员27",
    class_name: "计应2501",
    photo_url:
      "https://api.dicebear.com/9.x/notionists/svg?seed=WangSiyuan&backgroundColor=ffdfbf"
  },
  {
    student_no: "STU20250006",
    student_name: "演示人员36",
    class_name: "计应2501",
    photo_url:
      "https://api.dicebear.com/9.x/notionists/svg?seed=ZhaoZimo&backgroundColor=c0aede"
  },
  {
    student_no: "STU20250003",
    student_name: "演示人员10",
    class_name: "机电2501",
    photo_url:
      "https://api.dicebear.com/9.x/notionists/svg?seed=ZhouYutong&backgroundColor=d1d4f9"
  },
  {
    student_no: "STU20250007",
    student_name: "演示人员14",
    class_name: "机电2501",
    photo_url:
      "https://api.dicebear.com/9.x/notionists/svg?seed=SunJiacheng&backgroundColor=b6e3f4"
  },
  {
    student_no: "STU20250008",
    student_name: "演示人员23",
    class_name: "机电2501",
    photo_url:
      "https://api.dicebear.com/9.x/notionists/svg?seed=LiMingxuan&backgroundColor=ffd5dc"
  },
  {
    student_no: "STU20250004",
    student_name: "演示人员35",
    class_name: "护理2501",
    photo_url:
      "https://api.dicebear.com/9.x/notionists/svg?seed=XuJiacheng&backgroundColor=ffd5dc"
  },
  {
    student_no: "STU20250009",
    student_name: "演示人员07",
    class_name: "护理2501",
    photo_url:
      "https://api.dicebear.com/9.x/notionists/svg?seed=ZhouXinyi&backgroundColor=ffdfbf"
  },
  {
    student_no: "STU20250010",
    student_name: "演示人员02",
    class_name: "护理2501",
    photo_url:
      "https://api.dicebear.com/9.x/notionists/svg?seed=WuJianing&backgroundColor=d1d4f9"
  }
];

export const leaveClassNames = ["计应2501", "机电2501", "护理2501"];

export function studentsOfLeaveClass(className: string) {
  return leaveStudents.filter(item => item.class_name === className);
}

export function leaveStudentOf(studentNo: string) {
  return leaveStudents.find(item => item.student_no === studentNo);
}
