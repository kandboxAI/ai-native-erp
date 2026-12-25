"""制造异常通知；默认仅站内信，内容不携带业务自由文本。"""
from app.modules.notification_center.scene_policies import register_scene_policies

register_scene_policies((), (), None, in_app_only_scenes=("mes.outsource.due",))
SCENES=[]
for key,name in (("assigned","异常待处理"),("review","异常待复核"),("closed","异常已关闭"),("overdue","异常超时提醒")):
    SCENES.append(dict(scene_key=f"mes.exception.{key}",scene_name=name,module_code="mes",severity_code="important",
        description="制造异常责任处理和复核提醒",templates={"in_app":{"title_template":name+"：{case_no}","content_template":"异常单 {case_no}，处理期限 {due_at}。请进入异常处理查看并办理。"}},
        routes=[{"target_type_code":"actor","actor_key":actor,"org_scope_code":"event_organization"} for actor in ("owner","reporter")]
            + ([{"target_type_code":"permission","permission_key":"mes:exception:review","org_scope_code":"event_organization"}] if key == "review" else [])))

SCENES.append(dict(scene_key="mes.outsource.due", scene_name="委外交期提醒", module_code="mes", inbox_category="alert",
    severity_code="important", description="向委外下单人发送预计回厂提醒",
    templates={"in_app":{"title_template":"委外加工单{when}",
                         "content_template":"委外加工单 {order_no} 预计 {due} 回厂，{when}，请跟进。"}},
    routes=[{"target_type_code":"actor","actor_key":"buyer","org_scope_code":"event_organization"}]))

DESKTOP_SCENES = {
    "mes.quotation.progress": ("询价报价流转", "mes:quotation:list"),
    "mes.sales_order.progress": ("客户订单审核", "mes:sales_order:list"),
}
register_scene_policies((), (), None, in_app_only_scenes=tuple(DESKTOP_SCENES))
for key, (name, permission) in DESKTOP_SCENES.items():
    SCENES.append(dict(
        scene_key=key, scene_name=name, module_code="mes", severity_code="normal",
        description=f"{name}站内消息与桌面提醒", desktop_permission=permission,
        templates={"in_app": {"title_template": "{title}", "content_template": "{content}"}},
        routes=[],
    ))
