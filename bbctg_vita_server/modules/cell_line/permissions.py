from core.module_spec import ModuleAccess

# 登录即可查看和下单，仅登记审计资源名称。
ACCESS = ModuleAccess(module="cell_line", resources={"cell_line_order": "细胞下单"})
