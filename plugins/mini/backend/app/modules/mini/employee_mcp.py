"""已弃用：员工 MCP 与自助接口已并入主后端。

请使用管理端登录与 /api/mini/employee/*；MCP 地址为
MINI_EMPLOYEE_MCP_PUBLIC_URL + /mcp/mini/employee（默认挂在主 API 进程）。
"""


def main() -> int:
    print(
        "员工端独立进程已停用。请启动主后端（uvicorn app.main:app）；"
        "MCP 路由为 /mcp/mini/employee，员工使用管理端经营菜单中的费用报销、工资核算和连接 AI。",
        flush=True,
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
