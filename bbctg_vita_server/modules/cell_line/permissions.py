from core.module_spec import ModuleAccess, action, menu, page

ACCESS = ModuleAccess(
    module="cell_line",
    permissions=(
        page("cell_line.page.order", "细胞下单", resource="cell_line_order",
             route_path="/cell-line-construction/orders", sort_order=550, message="没有权限查看细胞下单"),
        action("cell_line.order.create", "新增细胞订单", resource="cell_line_order", action="create",
               ui_key="cell_line.order.create_button", parent_code="cell_line.page.order",
               sort_order=551, message="没有权限新增细胞订单"),
        page("cell_line.page.inventory", "细胞盘库", resource="cell_line_inventory",
             route_path="/cell-line-construction/inventory", sort_order=552, message="没有权限查看细胞盘库"),
        page("cell_line.page.query", "细胞查询", resource="cell_line_query",
             route_path="/cell-line-construction/query", sort_order=553, message="没有权限查看细胞查询"),
    ),
    resources={
        "cell_line_order": "细胞下单",
        "cell_line_inventory": "细胞盘库",
        "cell_line_query": "细胞查询",
    },
    features=(
        menu("menu.cell_line", "细胞系构建", "控制细胞系构建模块菜单显示", sort_order=55,
             path="/cell-line-construction", icon="lucide:flask-conical"),
        menu("menu.cell_line.order", "细胞下单", "控制细胞下单菜单显示", sort_order=5,
             path="/cell-line-construction/orders", icon="lucide:shopping-cart", parent_code="menu.cell_line"),
        menu("menu.cell_line.inventory", "细胞盘库", "控制细胞盘库菜单显示", sort_order=10,
             path="/cell-line-construction/inventory", icon="lucide:warehouse", parent_code="menu.cell_line"),
        menu("menu.cell_line.query", "细胞查询", "控制细胞查询菜单显示", sort_order=15,
             path="/cell-line-construction/query", icon="lucide:search", parent_code="menu.cell_line"),
    ),
)
