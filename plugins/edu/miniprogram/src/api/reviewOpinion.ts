/** Explicit confirmation for an approval, with a required reason for rejection. */
export async function requestReviewOpinion(approved: boolean, subject: string): Promise<string | null> {
  const opinion = await new Promise<string | null>(resolve => {
    uni.showModal({
      title: approved ? `通过${subject}` : `驳回${subject}`,
      editable: true,
      placeholderText: approved ? "可填写审批意见" : "请填写驳回原因",
      success: result => resolve(result.confirm ? String(result.content || "").trim() : null),
      fail: () => resolve(null),
    });
  });
  if (opinion === null) return null;
  if ((!approved && !opinion) || opinion.length > 500) {
    uni.showToast({ title: opinion.length > 500 ? "意见不能超过500字" : "请填写驳回原因", icon: "none" });
    return null;
  }
  return opinion;
}
