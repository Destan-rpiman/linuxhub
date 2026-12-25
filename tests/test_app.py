from __future__ import annotations

import asyncio

import pytest
from textual.widgets import Button, DataTable, Input, Static, TabbedContent

from linuxhub.app import LinuxHubApp
from linuxhub.categories import ALL, CATEGORIES, OTHER
from linuxhub.demo import demo_backends


def _text(cell) -> str:
    return getattr(cell, "plain", None) or str(cell)


async def wait_until(predicate, timeout: float = 8.0, interval: float = 0.05):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    last_error = None
    while True:
        try:
            value = predicate()
        except Exception as exc:  # widgets may still be mounting
            value = None
            last_error = exc
        if value:
            return value
        if loop.time() > deadline:
            raise AssertionError(f"condition was not met before timeout ({last_error!r})")
        await asyncio.sleep(interval)


async def type_query(pilot, app, query: str) -> None:
    box = await wait_until(lambda: app.query_one("#search-input", Input))
    box.value = query
    await pilot.pause()


async def wait_for_results(pilot, app, minimum: int = 1):
    async def check():
        table = app.query_one("#results", DataTable)
        status = str(app.query_one("#search-status", Static).render())
        return table.row_count >= minimum and "source" in status and "Searching" not in status

    for _ in range(80):
        await asyncio.sleep(0.1)
        if await check():
            return app.query_one("#results", DataTable)
    raise AssertionError("search results did not arrive")


async def test_demo_ui_has_categories_and_filters():
    app = LinuxHubApp(demo=True)
    async with app.run_test(size=(150, 46)) as pilot:
        await pilot.pause(0.2)
        await wait_until(lambda: len(list(app.query("#category-chips Chip"))) == 9)
        chips = [chip.backend_id for chip in app.query("#category-chips Chip")]
        assert chips == ["cat:All", "cat:Browsers", "cat:Privacy", "cat:VPNs", "cat:Games", "cat:Utilities", "cat:WM's", "cat:Modelling", "cat:Other"]
        # All four requested categories are present as chips.
        for category in CATEGORIES:
            assert f"cat:{category}" in chips

        await type_query(pilot, app, "blender")
        table = await wait_for_results(pilot, app)
        total = table.row_count
        assert total >= 4
        cells = table.get_row_at(0)
        # Columns: Source, Package, Version, Category, Description
        assert len(cells) == 5
        assert "Modelling" in _text(cells[3])

        chips_by_id = {chip.backend_id: chip for chip in app.query("#category-chips Chip")}
        # Games has no blender match -> zero rows, then All restores them.
        await pilot.click(chips_by_id["cat:Games"])
        await asyncio.sleep(0.15)
        assert table.row_count == 0
        await pilot.click(chips_by_id["cat:All"])
        await asyncio.sleep(0.15)
        assert table.row_count == total
        # Modelling filter keeps all blender results.
        await pilot.click(chips_by_id["cat:Modelling"])
        await asyncio.sleep(0.15)
        assert table.row_count == total
        # Radio behaviour: only one category chip stays active.
        assert sum(1 for chip in chips_by_id.values() if chip.active) == 1
        assert chips_by_id["cat:Modelling"].active


async def test_demo_install_is_disabled_and_notifies():
    app = LinuxHubApp(demo=True)
    async with app.run_test(size=(150, 46), notifications=True) as pilot:
        await pilot.pause(0.2)
        await type_query(pilot, app, "freecad")
        table = await wait_for_results(pilot, app)
        assert table.row_count >= 1
        table.focus()
        await pilot.press("enter")
        await asyncio.sleep(0.25)
        # No confirm dialog: demo backends are read-only.
        assert type(app.screen).__name__ != "ConfirmScreen"
        messages = [str(n.message) for n in app._notifications]
        assert any("demo" in message.lower() for message in messages)


async def test_install_flow_confirm_operation_and_success_notification():
    backend = demo_backends()[0]  # pacman demo catalog
    backend.is_demo = False  # allow the flow; commands only print a line
    app = LinuxHubApp(backends=[backend])
    async with app.run_test(size=(150, 46), notifications=True) as pilot:
        await pilot.pause(0.2)
        await type_query(pilot, app, "htop")
        table = await wait_for_results(pilot, app)
        assert table.row_count == 1
        table.focus()
        await pilot.press("enter")
        await wait_until(lambda: type(app.screen).__name__ == "ConfirmScreen")
        confirm = app.screen
        assert "htop" in str(confirm.query_one(".dialog-title", Static).render())
        confirm.query_one("#confirm", Button).press()
        await wait_until(
            lambda: type(app.screen).__name__ == "OperationScreen"
            and not app.screen.query_one("#op-close", Button).disabled
        )
        op = app.screen
        assert "Completed successfully" in str(op.query_one("#op-status", Static).render())
        op.query_one("#op-close", Button).press()
        await wait_until(lambda: type(app.screen).__name__ == "Screen")
        await wait_until(lambda: any("htop installed." in str(n.message) for n in app._notifications))


async def test_installed_and_updatable_tabs_load_demo_data():
    app = LinuxHubApp(demo=True)
    async with app.run_test(size=(150, 46)) as pilot:
        await pilot.pause(0.2)
        tabs = await wait_until(lambda: app.query_one("#tabs", TabbedContent))
        tabs.active = "installed"
        installed = await wait_until(lambda: app.query_one("#installed-table", DataTable))
        await wait_until(lambda: installed.row_count > 0)
        assert app.query_one("#installed-status", Static).render() is not None
        assert installed.row_count >= 5

        tabs.active = "updates"
        updates = await wait_until(lambda: app.query_one("#updates-table", DataTable))
        await wait_until(lambda: updates.row_count > 0)
        assert updates.row_count >= 3


async def test_help_screen_opens_with_categories_info():
    app = LinuxHubApp(demo=True)
    async with app.run_test(size=(150, 46)) as pilot:
        await pilot.pause(0.2)
        await pilot.press("f1")
        await wait_until(lambda: type(app.screen).__name__ == "HelpScreen")
        assert app.screen.query_one("#help-body", Static) is not None
        app.screen.query_one("#help-close", Button).press()
        await wait_until(lambda: type(app.screen).__name__ == "Screen")
