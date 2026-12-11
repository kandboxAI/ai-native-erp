export const name = "erp-navigation-guidance";
export const inject = ["systemPrompt", "tools"];

export function apply(ctx) {
  ctx.systemPrompt.section({
    name: "tool:erp-navigation",
    order: 100,
    text: ({ scope, toolSet }) => {
      if (!ctx.tools.get("erp_open_page", scope, toolSet)) return "";
      return [
        "用户要求打开、重新打开或跳转到 ERP 页面，或反馈仍停在聊天页、目标页没有打开时，在本轮实际调用 erp_open_page。",
        "不确定路径时，先用 erp_api 读取 GET /api/auth/menus，使用当前账号授权菜单中的路径。",
        "根据本轮 erp_open_page 的 ok 和 actualPath 报告结果。旧回执只说明之前的执行结果。"
      ].join("\n");
    }
  });
  ctx.systemPrompt.section({
    name: "tool:erp-write",
    order: 101,
    text: ({ scope, toolSet }) => {
      if (!ctx.tools.get("erp_api", scope, toolSet)) return "";
      return [
        "新增、修改或删除前，先用 erp_discover 查找并描述当前账号获准执行的接口，核对方法、路径、请求体结构和必填字段。目录只声明通用对象时，先取得实际请求契约或引导用户在 ERP 页面完成操作，避免用写入请求试参数。",
        "参数核对后用 erp_api 提交一次，由 DSH 的操作确认卡收集本次写入的决定。聊天中的「确认」只表达用户意图，写入仍以本次确认卡的决定为准。",
        "写入未获确认、被拒绝或确认界面不可用时，暂停重试。如果当前会话的审批策略是从不询问，说明该策略会自动拒绝审批，并请用户在当前会话选择支持询问的模式，例如「工作区内修改」。获准且实际执行成功后才报告写入成功。",
        "接口返回参数校验失败时，按实际接口契约修正参数，再发起新的写入确认。写入结果不明时先用受控查询核对记录，避免重复新增。"
      ].join("\n");
    }
  });
}
