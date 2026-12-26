"""RBAC 权限码字典与兼容展开规则（M2 v1.0 冻结版）。"""

from __future__ import annotations

WILDCARD_PERMISSION = "*:*:*"

# 权限点树：目录（模块）→ 菜单（页面访问码）→ 按钮（页面内操作码）
PERMISSION_TREE: tuple[dict, ...] = (
    {
        "type": "directory",
        "name": "AI 智能体",
        "children": (
            {
                "type": "menu",
                "name": "AI 工作台",
                "code": "ai:chat:use",
                "children": (),
            },
            {
                "type": "menu",
                "name": "知识库管理",
                "code": "ai:knowledge:view",
                "children": (
                    {
                        "type": "button",
                        "name": "知识库维护",
                        "code": "ai:knowledge:manage",
                    },
                ),
            },
        ),
    },
    {
        "type": "directory",
        "name": "生产管理",
        "children": (
            {
                "type": "menu",
                "name": "生产工单",
                "code": "mes:workorder:view",
                "children": (
                    {
                        "type": "button",
                        "name": "新建工单",
                        "code": "mes:workorder:create",
                    },
                    {
                        "type": "button",
                        "name": "编辑工单",
                        "code": "mes:workorder:edit",
                    },
                    {
                        "type": "button",
                        "name": "状态流转",
                        "code": "mes:workorder:status",
                    },
                    {
                        "type": "button",
                        "name": "删除工单",
                        "code": "mes:workorder:delete",
                    },
                ),
            },
            {
                "type": "menu",
                "name": "设备台账",
                "code": "mes:equipment:view",
                "children": (
                    {
                        "type": "button",
                        "name": "新增设备",
                        "code": "mes:equipment:create",
                    },
                    {
                        "type": "button",
                        "name": "编辑设备",
                        "code": "mes:equipment:edit",
                    },
                    {
                        "type": "button",
                        "name": "删除设备",
                        "code": "mes:equipment:delete",
                    },
                ),
            },
            {
                "type": "menu",
                "name": "生产报工",
                "code": "mes:report:view",
                "children": (
                    {
                        "type": "button",
                        "name": "提交报工",
                        "code": "mes:report:create",
                    },
                ),
            },
        ),
    },
    {
        "type": "directory",
        "name": "系统管理",
        "children": (
            {
                "type": "menu",
                "name": "角色管理",
                "code": "system:role:view",
                "children": (
                    {
                        "type": "button",
                        "name": "角色维护",
                        "code": "system:role:manage",
                    },
                ),
            },
            {
                "type": "menu",
                "name": "用户管理",
                "code": "system:user:view",
                "children": (
                    {
                        "type": "button",
                        "name": "用户维护",
                        "code": "system:user:manage",
                    },
                ),
            },
        ),
    },
)


def _collect_tree(
    nodes: tuple[dict, ...], parent_code: str | None = None
) -> tuple[set[str], dict[str, tuple[str, ...]]]:
    codes: set[str] = set()
    implied: dict[str, tuple[str, ...]] = {}
    for node in nodes:
        code = node.get("code")
        if code:
            codes.add(code)
            if parent_code:
                implied[code] = (parent_code,)
        child_codes, child_implied = _collect_tree(
            node.get("children", ()), code or parent_code
        )
        codes.update(child_codes)
        implied.update(child_implied)
    return codes, implied


ALL_PERMISSIONS = frozenset(_collect_tree(PERMISSION_TREE)[0])
IMPLIED_PERMISSIONS: dict[str, tuple[str, ...]] = _collect_tree(PERMISSION_TREE)[1]

LEGACY_PERMISSION_ALIASES: dict[str, tuple[str, ...]] = {
    "ai:mes:read": (
        "mes:workorder:view",
        "mes:equipment:view",
        "mes:report:view",
    ),
    "mes:workorder:manage": (
        "mes:workorder:view",
        "mes:workorder:create",
        "mes:workorder:edit",
        "mes:workorder:status",
        "mes:workorder:delete",
    ),
    "mes:equipment:manage": (
        "mes:equipment:view",
        "mes:equipment:create",
        "mes:equipment:edit",
        "mes:equipment:delete",
    ),
    "ai:knowledge:manage": ("ai:knowledge:view", "ai:knowledge:manage"),
    "system:role:manage": ("system:role:view", "system:role:manage"),
    "system:user:manage": ("system:user:view", "system:user:manage"),
}

ROLE_DATA_SCOPES = frozenset({"all", "own_or_assigned"})

OPERATOR_BASELINE_PERMISSIONS = (
    "ai:chat:use",
    "mes:workorder:view",
    "mes:equipment:view",
    "mes:report:view",
    "mes:report:create",
)


def expand_permissions(codes: list[str] | tuple[str, ...] | None) -> list[str]:
    """展开旧权限码与隐含权限，输出排序后的新权限码列表。"""
    if not codes:
        return []
    expanded: set[str] = set()
    for raw in codes:
        code = str(raw).strip()
        if not code:
            continue
        if code == WILDCARD_PERMISSION:
            return [WILDCARD_PERMISSION]
        if code in LEGACY_PERMISSION_ALIASES:
            expanded.update(LEGACY_PERMISSION_ALIASES[code])
        elif code in ALL_PERMISSIONS:
            expanded.add(code)
    for code in list(expanded):
        expanded.update(IMPLIED_PERMISSIONS.get(code, ()))
    return sorted(expanded)


def has_all_permissions(
    owned: list[str] | tuple[str, ...] | None,
    required: tuple[str, ...] | list[str],
) -> bool:
    owned_set = set(owned or [])
    if WILDCARD_PERMISSION in owned_set:
        return True
    return set(required).issubset(owned_set)


def has_any_permission(
    owned: list[str] | tuple[str, ...] | None,
    candidates: tuple[str, ...] | list[str],
) -> bool:
    owned_set = set(owned or [])
    if WILDCARD_PERMISSION in owned_set:
        return True
    return bool(owned_set.intersection(candidates))
