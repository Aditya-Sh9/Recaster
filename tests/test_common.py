"""Command-line quoting, autostart repair logic, link opening and PDF helpers."""
import pytest

import common
import engine


def test_quote_arg():
    assert common.quote_arg(r"C:\A B\x.exe") == r'"C:\A B\x.exe"'
    for bad in ('a"b', "a\x00b"):
        with pytest.raises(ValueError):
            common.quote_arg(bad)


def test_command_line_shape(monkeypatch):
    monkeypatch.setattr(common, "launcher", lambda: [r"C:\Apps\HC\Recaster.exe"])
    assert common.command_line(["--convert", '"%1"', "png"]) == r'"C:\Apps\HC\Recaster.exe" --convert "%1" png'
    assert common.command_line(["--convert", '"%1"', "a:1080"]).endswith(" a:1080")
    assert common.command_line(["x y"]).endswith('"x y"')


def test_command_target():
    assert common.command_target(r'"C:\A B\x.exe" --flag') == r"C:\A B\x.exe"
    assert common.command_target(r"C:\x.exe --flag") == r"C:\x.exe"
    assert common.command_target("") == ""


def test_repair_autostart(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(common, "set_autostart", lambda on: calls.append(on))
    monkeypatch.setattr(common, "command_line", lambda extra: '"C:\\new\\Recaster.exe"')
    monkeypatch.setattr(common, "autostart_value", lambda: None)
    assert not common.repair_autostart() and calls == []  # off stays off
    monkeypatch.setattr(common, "autostart_value", lambda: '"C:\\new\\Recaster.exe"')
    assert not common.repair_autostart()  # already correct
    exe = tmp_path / "Other.exe"
    exe.write_bytes(b"")
    monkeypatch.setattr(common, "autostart_value", lambda: f'"{exe}"')
    assert not common.repair_autostart()  # another valid copy: untouched
    monkeypatch.setattr(common, "autostart_value", lambda: '"C:\\moved\\gone\\Recaster.exe"')
    assert common.repair_autostart() and calls == [True]


def test_open_url_only_https(monkeypatch):
    import webbrowser
    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda u: opened.append(u) or True)
    assert not common.open_url("file:///C:/Windows/System32/calc.exe")
    assert not common.open_url("http://example.com")
    assert common.open_url(common.RELEASES_URL) and opened == [common.RELEASES_URL]


def test_pdf_dpi_cap():
    assert engine.pdf_dpi(595, 842) == 150
    big = engine.pdf_dpi(5000, 5000)
    assert big < 150 and (5000 / 72 * big) ** 2 <= 40_000_000


def test_group_lines():
    lines = [(759, 737, "Heading"), (698, 687, "line one"), (680, 669, "line two"), (609, 598, "Next para")]
    assert engine.group_lines(lines) == ["Heading", "line one line two", "Next para"]
    assert engine.group_lines([]) == []
