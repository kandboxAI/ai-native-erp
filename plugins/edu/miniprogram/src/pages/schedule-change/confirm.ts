import { decideMobileScheduleChange } from "@plugins/edu/miniprogram/src/api/eduMobile";

export async function confirmScheduleChange(id: string, approved: boolean, orgId?: string) {
  const note = await new Promise<string | null>(resolve => {
    uni.showModal({
      title: approved ? "确认接受本次安排" : "拒绝本次安排",
      editable: true,
      placeholderText: approved ? "可填写确认意见" : "请填写拒绝原因",
      success: result => resolve(result.confirm ? String(result.content || "").trim() : null),
      fail: () => resolve(null),
    });
  });
  if (note === null) return false;
  if ((!approved && !note) || note.length > 500) {
    uni.showToast({ title: note.length > 500 ? "意见不能超过500字" : "请填写拒绝原因", icon: "none" });
    return false;
  }
  await decideMobileScheduleChange(id, approved, note, orgId);
  uni.showToast({ title: approved ? "已确认，等待教务审批" : "已拒绝", icon: "success" });
  return true;
}
