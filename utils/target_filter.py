def parse_target_filter(values: list[str] | None) -> set[str]:
    selected: set[str] = set()
    for value in values or []:
        for item in str(value).split(","):
            name = item.strip()
            if name:
                selected.add(name)
    return selected


def get_selected_targets(pytest_config) -> set[str]:
    return parse_target_filter(pytest_config.getoption("--target", default=[]))


def filter_items_by_target(items, selected: set[str], name_getter):
    if not selected:
        return list(items)
    return [item for item in items if name_getter(item) in selected]


def filter_target_dict(targets: dict, selected: set[str]) -> dict:
    if not selected:
        return targets
    return {name: cfg for name, cfg in targets.items() if name in selected}
