from crispr_drawer.ui import app_title


def test_ui_title_is_governed_name() -> None:
    assert app_title() == "The CRISPR Drawer"
