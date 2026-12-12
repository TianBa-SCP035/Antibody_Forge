from modules.discovery.workbench.constants import MOUSE_STRAIN_OPTIONS

STATUS_WAIT_ORDER = "待下单"
STATUS_WAIT_BUILD = "待构建"
STATUS_BUILDING = "构建中"
STATUS_BUILD_DONE = "构建完成"
STATUS_WAIT_TRANSFECTION = "待转染"
STATUS_TRANSFECTING = "转染中"
STATUS_SYNTHESIZING = "合成中"
STATUS_WAIT_ASSAY = "待检测"
STATUS_ASSAYING = "检测中"
STATUS_COMPLETED = "已完成"
STATUS_CANCELLED = "已取消"
STATUS_OPTIONS = (
    STATUS_WAIT_ORDER,
    STATUS_WAIT_BUILD,
    STATUS_BUILDING,
    STATUS_BUILD_DONE,
    STATUS_WAIT_TRANSFECTION,
    STATUS_TRANSFECTING,
    STATUS_SYNTHESIZING,
    STATUS_WAIT_ASSAY,
    STATUS_ASSAYING,
    STATUS_COMPLETED,
    STATUS_CANCELLED,
)
# 从序列改造下到 A 组后的中间状态。推导和外部同步都不要盖掉；没进过 A 组的单不要写成这五个。
A_GROUP_HELD_STATUSES = frozenset({
    STATUS_WAIT_BUILD,
    STATUS_BUILDING,
    STATUS_BUILD_DONE,
    STATUS_WAIT_TRANSFECTION,
    STATUS_TRANSFECTING,
})
TERMINAL_STATUSES = frozenset({STATUS_COMPLETED, STATUS_CANCELLED})
ACTIVE_STATUSES = frozenset(
    {
        STATUS_WAIT_ORDER,
        STATUS_SYNTHESIZING,
        STATUS_WAIT_ASSAY,
        STATUS_ASSAYING,
    }
)

AFFINITY_STATUS_WAIT = "亲和力待检测"
AFFINITY_STATUS_ASSAYING = "亲和力检测中"
AFFINITY_STATUS_COMPLETED = "亲和力已完成"
AFFINITY_STATUS_NOT_REQUIRED = "亲和力不适用"
AFFINITY_STATUS_OPTIONS = (
    AFFINITY_STATUS_WAIT,
    AFFINITY_STATUS_ASSAYING,
    AFFINITY_STATUS_COMPLETED,
    AFFINITY_STATUS_NOT_REQUIRED,
)

FLOW_STATUS_WAIT = "流式待检测"
FLOW_STATUS_COMPLETED = "流式已完成"
FLOW_STATUS_NOT_REQUIRED = "流式不适用"
FLOW_STATUS_OPTIONS = (
    FLOW_STATUS_WAIT,
    FLOW_STATUS_COMPLETED,
    FLOW_STATUS_NOT_REQUIRED,
)
# 流式待检测页手选的状态。没手选时：已经是需重检的不按日期改走；其余有流式日期写成已完成；
# 没有流式日期且计划日早于今天写成待做PPT；计划日是今天或以后写成检测中；两个日期都空写成未检测。待检测仍可手选。
# 未检测（重检）只由勾选写入，不进下拉。这些都写在 flow_status，不改主状态。
FLOW_PAGE_UNCHECKED = "未检测"
FLOW_PAGE_PLANNED = "待检测"
FLOW_PAGE_RUNNING = "检测中"
FLOW_PAGE_NEED_RECHECK = "需重检"
FLOW_PAGE_PPT = "待做PPT"
FLOW_PAGE_DONE = "已完成"
FLOW_PAGE_RECHECK = "未检测（重检）"
FLOW_PAGE_SELECTABLE = (
    FLOW_PAGE_UNCHECKED,
    FLOW_PAGE_PLANNED,
    FLOW_PAGE_RUNNING,
    FLOW_PAGE_NEED_RECHECK,
    FLOW_PAGE_PPT,
    FLOW_PAGE_DONE,
)
FLOW_PAGE_HELD = frozenset({*FLOW_PAGE_SELECTABLE, FLOW_PAGE_RECHECK})
# 这一页要列出的流式状态。旧值留着显示，流式不适用和空值不进。
FLOW_PAGE_LIST_STATUSES = FLOW_PAGE_HELD | {FLOW_STATUS_WAIT, FLOW_STATUS_COMPLETED}
# 已完成和旧的流式已完成在流式页默认排序里永远垫底。
FLOW_PAGE_FINISHED = frozenset({FLOW_PAGE_DONE, FLOW_STATUS_COMPLETED})

UNCLAIMED_OWNER = "无人问津"
CLAIM_RETURN_DAYS = 7

ORDER_KIND_NORMAL = "常规合成"
ORDER_KIND_ENGINEERING = "改造"
ORDER_KIND_OPTIONS = (
    ORDER_KIND_NORMAL,
    ORDER_KIND_ENGINEERING,
)

SUPPLY_MODE_ARRIVAL = "合成到货"
SUPPLY_MODE_INTERNAL = "内部转染"
SUPPLY_MODE_ISOTYPE = "改亚型"
SUPPLY_MODE_OPTIONS = (
    SUPPLY_MODE_ARRIVAL,
    SUPPLY_MODE_INTERNAL,
    SUPPLY_MODE_ISOTYPE,
)
# 转染与表达的工单号前缀。交接生成的合成单，订单号写转染工单号，只由交接写入，不能手填或修改。
TRANSFECTION_ORDER_PREFIX = "TRF-"

AFFINITY_RESULT_NORMAL = "正常"
AFFINITY_RESULT_FEW = "阳性极少"
AFFINITY_RESULT_ALL_NEG = "全阴"
AFFINITY_RESULT_OPTIONS = (
    AFFINITY_RESULT_NORMAL,
    AFFINITY_RESULT_FEW,
    AFFINITY_RESULT_ALL_NEG,
)

SELECTION_METHOD_OPTIONS = (
    "EYE",
    "DS",
    "DS_JX",
    "DS_RH",
    "JX_P",
    "JX_C",
    "RH_P",
    "RH_C",
    "D",
    "D_JX",
    "D_RH",
    "D模型",
    "D模型-3轮",
    "P",
)
# 补挑单独记在「是否补挑」；挑选方式里填了「补挑」会转过去
RECHOOSE_TOKEN = "补挑"
RECHOOSE_OPTIONS = ("是", "否")

TARGET_TYPE_OPTIONS = (
    "分泌型",
    "I型跨膜",
    "II型跨膜",
    "III型跨膜",
    "IV型跨膜",
    "单次跨膜",
    "多次穿膜",
    "GPI锚定",
    "细胞膜蛋白",
    "外周膜蛋白",
    "脂锚定蛋白",
    "胞内蛋白",
    "其他",
)

TARGET_COLOR_OPTIONS = (
    "yellow",
    "orange",
    "red",
    "green",
    "blue",
    "purple",
)

# 此前的订单已按总工单 Excel 导入对齐；只为 One 在此之后新建的订单自动建单
ONE_AUTO_CREATE_SINCE = "2026-11-01"
ONE_AUTO_CREATED_BY = "One同步"

ENG_TYPE_OPTIONS = (
    "亲和力",
    "人源化",
    "去PTM",
    "Tm",
    "PI",
    "亲水性",
    "稳定性",
    "CIC",
    "HIC",
    "Tagg",
    "糖基化",
    "氧化风险",
    "脱酰胺风险",
    "同家族交叉",
    "VHH序列改造",
    "改亚型",
    "其他",
)

ENG_METHOD_OPTIONS = (
    "AI",
    "NGS姐妹克隆",
    "理性设计",
    "饱和突变",
    "其他",
)

SYNTHETIC_CORP_OPTIONS = (
    "君跻",
    "擎科",
    "金斯瑞",
    "内部",
)
INTERNAL_CORP = "内部"

DRIFT_COMPARE_FIELDS = (
    "order_no",
    "synthetic_corp",
    "synthetic_count",
    "synthetic_date",
    "selection_method",
    "is_rechoose",
)

DRIFT_FIELD_LABELS = {
    "order_no": "订单号",
    "synthetic_corp": "合成公司",
    "synthetic_count": "合成个数",
    "synthetic_date": "合成日期",
    "selection_method": "挑选方式",
    "is_rechoose": "是否补挑",
}

__all__ = [
    "A_GROUP_HELD_STATUSES",
    "ACTIVE_STATUSES",
    "AFFINITY_STATUS_ASSAYING",
    "AFFINITY_STATUS_COMPLETED",
    "AFFINITY_STATUS_NOT_REQUIRED",
    "AFFINITY_STATUS_OPTIONS",
    "AFFINITY_STATUS_WAIT",
    "AFFINITY_RESULT_ALL_NEG",
    "AFFINITY_RESULT_FEW",
    "AFFINITY_RESULT_NORMAL",
    "AFFINITY_RESULT_OPTIONS",
    "CLAIM_RETURN_DAYS",
    "DRIFT_COMPARE_FIELDS",
    "DRIFT_FIELD_LABELS",
    "ENG_METHOD_OPTIONS",
    "ENG_TYPE_OPTIONS",
    "FLOW_PAGE_DONE",
    "FLOW_PAGE_FINISHED",
    "FLOW_PAGE_HELD",
    "FLOW_PAGE_LIST_STATUSES",
    "FLOW_PAGE_NEED_RECHECK",
    "FLOW_PAGE_PLANNED",
    "FLOW_PAGE_PPT",
    "FLOW_PAGE_RECHECK",
    "FLOW_PAGE_RUNNING",
    "FLOW_PAGE_SELECTABLE",
    "FLOW_PAGE_UNCHECKED",
    "FLOW_STATUS_COMPLETED",
    "FLOW_STATUS_NOT_REQUIRED",
    "FLOW_STATUS_OPTIONS",
    "FLOW_STATUS_WAIT",
    "MOUSE_STRAIN_OPTIONS",
    "ONE_AUTO_CREATE_SINCE",
    "ONE_AUTO_CREATED_BY",
    "ORDER_KIND_ENGINEERING",
    "ORDER_KIND_NORMAL",
    "ORDER_KIND_OPTIONS",
    "RECHOOSE_OPTIONS",
    "RECHOOSE_TOKEN",
    "SELECTION_METHOD_OPTIONS",
    "STATUS_ASSAYING",
    "STATUS_BUILDING",
    "STATUS_BUILD_DONE",
    "STATUS_CANCELLED",
    "STATUS_COMPLETED",
    "STATUS_OPTIONS",
    "STATUS_SYNTHESIZING",
    "STATUS_TRANSFECTING",
    "STATUS_WAIT_ASSAY",
    "STATUS_WAIT_BUILD",
    "STATUS_WAIT_ORDER",
    "STATUS_WAIT_TRANSFECTION",
    "SUPPLY_MODE_ARRIVAL",
    "SUPPLY_MODE_INTERNAL",
    "SUPPLY_MODE_ISOTYPE",
    "SUPPLY_MODE_OPTIONS",
    "SYNTHETIC_CORP_OPTIONS",
    "TARGET_COLOR_OPTIONS",
    "TARGET_TYPE_OPTIONS",
    "TERMINAL_STATUSES",
    "TRANSFECTION_ORDER_PREFIX",
    "UNCLAIMED_OWNER",
]
