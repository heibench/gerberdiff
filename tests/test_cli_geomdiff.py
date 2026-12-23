"""Tests for the `gerberdiff geomdiff` CLI subcommand."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner, Result

from gerberdiff.cli import cli
from tests.cairo_support import CAIRO_SKIP_REASON, HAS_CAIRO

_HEADER = "%FSLAX26Y26*%\n%MOIN*%\n"
_FOOTER = "M02*\n"


def _run(*args: str) -> Result:
    runner = CliRunner()
    return runner.invoke(cli, list(args))


def _write_board(directory: Path, pad_x_units: int) -> None:
    """One-layer board with a single 0.1-in pad at the given X (1e-6 in)."""
    directory.mkdir(parents=True, exist_ok=True)
    src = _HEADER + "%ADD10C,0.1*%\nD10*\n" + f"X{pad_x_units}Y0D03*\n" + _FOOTER
    (directory / "board-F.Cu.gbr").write_text(src)


# ---------------------------------------------------------------------------
# Basic invocation
# ---------------------------------------------------------------------------


def test_geomdiff_missing_dir(tmp_path: Path) -> None:
    after = tmp_path / "after"
    after.mkdir()
    result = _run("geomdiff", str(tmp_path / "nonexistent"), str(after))
    assert result.exit_code != 0


def test_geomdiff_empty_dirs_exit_0(tmp_path: Path) -> None:
    before, after = tmp_path / "b", tmp_path / "a"
    before.mkdir()
    after.mkdir()
    result = _run("geomdiff", str(before), str(after))
    assert result.exit_code == 0
    assert "0/0 layers changed" in result.output


def test_geomdiff_identical_no_changes(tmp_path: Path) -> None:
    _write_board(tmp_path / "b", 0)
    _write_board(tmp_path / "a", 0)
    result = _run("geomdiff", str(tmp_path / "b"), str(tmp_path / "a"))
    assert result.exit_code == 0
    assert "0/1 layers changed, 0 changes" in result.output


def test_geomdiff_moved_pad_detected(tmp_path: Path) -> None:
    _write_board(tmp_path / "b", 0)
    _write_board(tmp_path / "a", 3937)  # 0.1 mm
    result = _run("geomdiff", str(tmp_path / "b"), str(tmp_path / "a"))
    assert result.exit_code == 0
    assert "1/1 layers changed, 1 changes" in result.output


def test_geomdiff_fail_on_diff(tmp_path: Path) -> None:
    _write_board(tmp_path / "b", 0)
    _write_board(tmp_path / "a", 3937)
    result = _run("geomdiff", str(tmp_path / "b"), str(tmp_path / "a"), "--fail-on-diff")
    assert result.exit_code == 1


def test_geomdiff_fail_on_diff_clean_exit_0(tmp_path: Path) -> None:
    _write_board(tmp_path / "b", 0)
    _write_board(tmp_path / "a", 0)
    result = _run("geomdiff", str(tmp_path / "b"), str(tmp_path / "a"), "--fail-on-diff")
    assert result.exit_code == 0


def test_geomdiff_quiet_suppresses_output(tmp_path: Path) -> None:
    _write_board(tmp_path / "b", 0)
    _write_board(tmp_path / "a", 0)
    result = _run("geomdiff", str(tmp_path / "b"), str(tmp_path / "a"), "-q")
    assert result.exit_code == 0
    assert result.output == ""


def test_geomdiff_verbose_lists_changes(tmp_path: Path) -> None:
    _write_board(tmp_path / "b", 0)
    _write_board(tmp_path / "a", 3937)
    result = _run("geomdiff", str(tmp_path / "b"), str(tmp_path / "a"), "-v")
    assert result.exit_code == 0
    assert "moved flash" in result.output
    assert "d=(" in result.output


# ---------------------------------------------------------------------------
# Outputs
# ---------------------------------------------------------------------------


def test_geomdiff_json_report(tmp_path: Path) -> None:
    _write_board(tmp_path / "b", 0)
    _write_board(tmp_path / "a", 3937)
    out = tmp_path / "report.json"
    result = _run("geomdiff", str(tmp_path / "b"), str(tmp_path / "a"), "--out-json", str(out))
    assert result.exit_code == 0
    data = json.loads(out.read_text())
    assert data["version"] == 3
    assert data["mode"] == "geometry"
    assert data["summary"]["total_changes"] == 1
    assert data["tolerances"]["move_tol_mm"] == 0.005
    assert data["layers"][0]["counts"]["moved"] == 1


def test_geomdiff_json_no_overwrite(tmp_path: Path) -> None:
    _write_board(tmp_path / "b", 0)
    _write_board(tmp_path / "a", 0)
    out = tmp_path / "report.json"
    out.write_text("{}")
    result = _run("geomdiff", str(tmp_path / "b"), str(tmp_path / "a"), "--out-json", str(out))
    assert result.exit_code == 64, "an existing output file is a usage error (EX_USAGE)"
    assert "already exists" in result.output


def test_geomdiff_svg_output(tmp_path: Path) -> None:
    _write_board(tmp_path / "b", 0)
    _write_board(tmp_path / "a", 3937)
    svg_dir = tmp_path / "svg"
    result = _run("geomdiff", str(tmp_path / "b"), str(tmp_path / "a"), "--out-svg", str(svg_dir))
    assert result.exit_code == 0
    svg_path = svg_dir / "board-F.Cu_geomdiff.svg"
    assert svg_path.exists()
    assert svg_path.read_text().startswith("<svg")


# ---------------------------------------------------------------------------
# Tolerance flags
# ---------------------------------------------------------------------------


def test_geomdiff_move_tol_flag(tmp_path: Path) -> None:
    """Raising --move-tol above the displacement reclassifies as unchanged."""
    _write_board(tmp_path / "b", 0)
    _write_board(tmp_path / "a", 3937)  # 0.1 mm
    result = _run("geomdiff", str(tmp_path / "b"), str(tmp_path / "a"), "--move-tol", "0.15")
    assert result.exit_code == 0
    assert "0 changes" in result.output


def test_geomdiff_gate_radius_flag(tmp_path: Path) -> None:
    """Shrinking --gate-radius below the displacement yields add + remove."""
    _write_board(tmp_path / "b", 0)
    _write_board(tmp_path / "a", 3937)
    result = _run("geomdiff", str(tmp_path / "b"), str(tmp_path / "a"), "--gate-radius", "0.05")
    assert result.exit_code == 0
    assert "2 changes" in result.output


def test_geomdiff_layer_filter(tmp_path: Path) -> None:
    _write_board(tmp_path / "b", 0)
    _write_board(tmp_path / "a", 3937)
    result = _run("geomdiff", str(tmp_path / "b"), str(tmp_path / "a"), "--layer", "no-such-layer")
    assert result.exit_code == 0
    assert "0/0 layers changed" in result.output


# ---------------------------------------------------------------------------
# Error paths
# ---------------------------------------------------------------------------


def test_geomdiff_parse_error_exit_4(tmp_path: Path) -> None:
    before, after = tmp_path / "b", tmp_path / "a"
    before.mkdir()
    after.mkdir()
    # Unknown macro reference is a fatal Error-severity diagnostic.
    bad = _HEADER + "%ADD10NOSUCHMACRO*%\nD10*\nX0Y0D03*\n" + _FOOTER
    (before / "board-F.Cu.gbr").write_text(bad)
    (after / "board-F.Cu.gbr").write_text(bad)
    result = _run("geomdiff", str(before), str(after))
    assert result.exit_code == 4, "a file that cannot be parsed is an error, not a verdict"
    assert "error" in result.output.lower()


# ---------------------------------------------------------------------------
# Undefined apertures (issue #17)
# ---------------------------------------------------------------------------


def _write_board_with_undefined_aperture(directory: Path) -> None:
    """The same pad, plus a second flash on a D-code that is never defined."""
    directory.mkdir(parents=True, exist_ok=True)
    src = _HEADER + "%ADD10C,0.1*%\nD10*\nX0Y0D03*\n" + "D11*\nX500000Y500000D03*\n" + _FOOTER
    (directory / "board-F.Cu.gbr").write_text(src)


def test_geomdiff_undefined_aperture_fails_the_gate(tmp_path: Path) -> None:
    """An added pad on an undefined aperture must not read as "no changes".

    The flash is dropped from the geometry, so before this was reported the
    comparison came back 0 changes at exit 0 and a real fabrication change
    passed the gate invisibly.
    """
    _write_board(tmp_path / "b", 0)
    _write_board_with_undefined_aperture(tmp_path / "a")
    result = _run("geomdiff", str(tmp_path / "b"), str(tmp_path / "a"), "--fail-on-diff")
    # 4, not 2: the file could not be parsed at all. Exit 2 is now reserved for a
    # comparison that ran but could not be completed (A3).
    assert result.exit_code == 4, result.output
    assert "undefined aperture D11" in result.output
    assert "0 changes" not in result.output


# ---------------------------------------------------------------------------
# Drill files: slots and omitted axes (#37)
# ---------------------------------------------------------------------------

_DRILL_HEAD = "M48\nMETRIC,TZ\nT1C1.0\n%\nT1\n"


@pytest.mark.parametrize(
    "command",
    [
        "geomdiff",
        pytest.param("diff", marks=pytest.mark.skipif(not HAS_CAIRO, reason=CAIRO_SKIP_REASON)),
    ],
)
@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        ("X1.0Y2.0G85X4.0Y2.0", "X2.0Y2.0G85X4.0Y2.0", 1),  # slot start moved
        ("X1.0Y2.0G85X4.0Y2.0", "X1.0Y2.0G85X5.0Y2.0", 1),  # slot end moved
        ("X1.0Y2.0G85X4.0Y2.0", "X4.0Y2.0", 1),  # slot became a round hole
        ("X1.0Y1.0\nY3.0", "X0.0Y3.0\nX1.0Y1.0", 1),  # omitted X is not zero
        ("X1.0Y1.0\nY3.0", "X1.0Y1.0\nX1.0Y3.0", 0),  # same holes, written in full
    ],
)
def test_drill_changes_reach_the_exit_code(
    tmp_path: Path, command: str, before: str, after: str, expected: int
) -> None:
    for side, body in (("a", before), ("b", after)):
        (tmp_path / side).mkdir()
        (tmp_path / side / "board-PTH.drl").write_text(f"{_DRILL_HEAD}{body}\nM30\n")
    result = _run(command, str(tmp_path / "a"), str(tmp_path / "b"), "--fail-on-diff")
    # An uncaught exception also exits 1, which must not pass for "different".
    assert result.exception is None or isinstance(result.exception, SystemExit)
    assert result.exit_code == expected, result.output


def test_slot_with_undefined_tool_is_indeterminate(tmp_path: Path) -> None:
    for side, x in (("a", "4.0"), ("b", "5.0")):
        (tmp_path / side).mkdir()
        body = f"{_DRILL_HEAD}T9\nX1.0Y2.0G85X{x}Y2.0\nM30\n"
        (tmp_path / side / "board-PTH.drl").write_text(body)
    result = _run("geomdiff", str(tmp_path / "a"), str(tmp_path / "b"))
    assert result.exit_code == 2, result.output
    assert "macro" not in result.output


# ---------------------------------------------------------------------------
# Macro bodies (#38) and files that share a stem (#39)
# ---------------------------------------------------------------------------


def _macro_board(directory: Path, body: str) -> None:
    directory.mkdir()
    src = _HEADER + f"%AMPAD*\n{body}*%\n%ADD10PAD*%\nD10*\nX1000000Y0D03*\n" + _FOOTER
    (directory / "board-F.Cu.gbr").write_text(src)


@pytest.mark.parametrize(
    ("after_body", "expected"),
    [("1,1,0.2,0,0", 1), ("1,1,0.1,0,0", 0), ("0 a comment*\n1,1,0.1,0,0", 0)],
)
def test_macro_body_change_is_a_change(tmp_path: Path, after_body: str, expected: int) -> None:
    _macro_board(tmp_path / "a", "1,1,0.1,0,0")
    _macro_board(tmp_path / "b", after_body)
    result = _run("geomdiff", str(tmp_path / "a"), str(tmp_path / "b"), "--fail-on-diff")
    assert result.exit_code == expected, result.output


@pytest.mark.parametrize("changed", ["board.gtl", "board.gbl", "board.gts"])
@pytest.mark.parametrize("selected", [(), ("--layer", "board"), ("--layer", "{changed}")])
def test_change_in_any_file_sharing_a_stem(
    tmp_path: Path, changed: str, selected: tuple[str, ...]
) -> None:
    for side in ("a", "b"):
        (tmp_path / side).mkdir()
        for name in ("board.gtl", "board.gbl", "board.gts"):
            x = 2 if side == "b" and name == changed else 1
            src = f"{_HEADER}%ADD10C,0.1*%\nD10*\nX{x}000000Y0D03*\n{_FOOTER}"
            (tmp_path / side / name).write_text(src)
    args = [a.format(changed=changed) for a in selected]
    result = _run("geomdiff", str(tmp_path / "a"), str(tmp_path / "b"), "--fail-on-diff", *args)
    assert result.exit_code == 1, result.output
