"""Spec 0032: the renderer's own code without Chrome (AC-7, AC-9), its adapter, and its isolation (AC-8)."""

import asyncio
import sys
import time
from pathlib import Path

import httpx
import pytest
import yaml

from services.scene_render import main
from shared import scene_render_client as client

ROOT = Path(__file__).resolve().parents[1]
BODY = {"html": "<p id='a'>{x}</p>", "css": "#a{color:red}", "js": 'tl.to("#a",{x:1},0);', "seconds": 4.21,
        "background": "#F4EFE6", "ink": "#111111", "font": "alfa-slab-one"}


@pytest.fixture
def assets(tmp_path, monkeypatch):
    for name in ("gsap.min.js", *main.FONTS.values()):
        (tmp_path / name).write_bytes(b"x")
    monkeypatch.setattr(main, "ASSETS", tmp_path)


class Runner:
    """Stands in for hyperframes and ffmpeg: writes the file each one would write."""

    def __init__(self, fail=None):
        self.calls, self.folders, self.pages, self.fail, self.active, self.most = [], [], [], fail, 0, 0

    async def __call__(self, argv, cwd, limit_s):
        self.active += 1
        self.most = max(self.most, self.active)
        await asyncio.sleep(0.01)
        self.active -= 1
        self.calls.append((argv, limit_s))
        self.folders.append(cwd)
        self.pages.append((cwd / "index.html").read_text(encoding="utf-8"))
        if self.fail:
            raise main.RenderError(self.fail)
        if argv[0] == "hyperframes":
            (cwd / "clip.mp4").write_bytes(b"clip")
        else:
            (cwd / "sheet.jpg").write_bytes(b"sheet")


def _http(runner):
    return httpx.ASGITransport(app=main.create_app(runner))


async def _render(runner, **change):
    body = {**BODY, **change}
    return await client.render(body, body["seconds"], background=body["background"], ink=body["ink"],
                               font=body["font"], transport=_http(runner))


def test_the_page_never_fakes_a_bold_or_italic():
    """Each typeface has one weight; a thickened letter runs into the next one."""
    assert "#root *{font-family:Scene!important;font-synthesis:none!important}" in main.page(main.RenderRequest(**BODY))


@pytest.mark.parametrize("seconds", [4.0, 4.0001, 4.21, 7.333333, 19.99])
def test_whole_frames(seconds):
    length = main.whole_frames(seconds)
    assert -0.001 <= length - seconds < 1 / 30 + 0.001
    assert abs(length * 30 - round(length * 30)) < 1e-6


async def test_code_in_clip_and_stills_out(assets):
    runner = Runner()
    made = await _render(runner)
    assert (made.clip, made.sheet) == (b"clip", b"sheet")
    page = runner.pages[0]
    assert "<p id='a'>{x}</p>" in page and BODY["css"] in page and BODY["js"] in page
    assert page.count('data-duration="4.2333"') == 2 and "AlfaSlabOne-Regular.ttf" in page
    (render, limit), (stills, _) = runner.calls
    assert render[:2] == ["hyperframes", "render"] and 60 < limit < 420
    assert stills.count("-ss") == 3
    assert not runner.folders[0].exists()  # nothing is left behind


async def test_one_render_at_a_time(assets):
    runner = Runner()
    service = _http(runner)
    await asyncio.gather(*(client.render(BODY, 5.0, background="#000000", ink="#ffffff", font="archivo-black",
                                         transport=service) for _ in range(3)))
    assert len(runner.calls) == 6
    assert runner.most == 1


@pytest.mark.parametrize("change", [{"font": "dejavu-serif-bold"}, {"seconds": 0.2}, {"seconds": 99},
                                    {"background": "red;}"}, {"html": ""}])
async def test_bad_requests_never_start_a_program(assets, change):
    runner = Runner()
    with pytest.raises(client.SceneRenderFailed):
        await _render(runner, **change)
    assert runner.calls == []


async def test_failures_reach_the_caller_as_one_kind(assets):
    with pytest.raises(client.SceneRenderFailed, match="no frames"):
        await _render(Runner(fail="no frames"))

    def down(request):
        raise httpx.ConnectError("refused")

    for transport in (httpx.MockTransport(down), httpx.MockTransport(lambda r: httpx.Response(200, json={"clip": 1}))):
        with pytest.raises(client.SceneRenderFailed):
            await client.render(BODY, 5.0, background="#000000", ink="#ffffff", font="archivo-black", transport=transport)


async def test_a_timeout_ends_everything_it_started(tmp_path):
    # The child would write a file later. It leads a session of its own, as the browser does.
    child = "import time,pathlib; time.sleep(1.5); pathlib.Path('late').write_text('x')"
    parent = f"import subprocess,sys,time; subprocess.Popen([sys.executable,'-c',{child!r}], start_new_session=True); time.sleep(30)"
    started = time.monotonic()
    with pytest.raises(main.RenderError, match="longer than"):
        await main.run([sys.executable, "-c", parent], tmp_path, 0.7)
    assert time.monotonic() - started < 5
    await asyncio.sleep(1.5)
    assert not (tmp_path / "late").exists()


async def test_a_failure_leaves_nothing_behind(tmp_path):
    child = "import time,pathlib; time.sleep(1.5); pathlib.Path('late').write_text('x')"
    parent = ("import subprocess,sys; subprocess.Popen([sys.executable,'-c'," + repr(child) + "], start_new_session=True, "
              "stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); sys.exit('broken')")
    with pytest.raises(main.RenderError, match="broken"):
        await main.run([sys.executable, "-c", parent], tmp_path, 20)
    await asyncio.sleep(1.8)
    assert not (tmp_path / "late").exists()


async def test_a_failing_program_says_why(tmp_path):
    with pytest.raises(main.RenderError, match="broken"):
        await main.run([sys.executable, "-c", "import sys; sys.exit('broken')"], tmp_path, 20)


def test_compose_isolates_the_renderer():
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    box = compose["services"]["scene_render"]
    assert not {"env_file", "environment", "ports", "volumes", "privileged", "network_mode", "secrets"} & set(box)
    assert box["networks"] == ["scenes"] and compose["networks"]["scenes"]["internal"] is True
    # Without it the host's published ports, Postgres among them, are in reach.
    assert compose["networks"]["scenes"]["driver_opts"] == {"com.docker.network.bridge.gateway_mode_ipv4": "isolated"}
    assert box["security_opt"] == ["no-new-privileges:true"] and box["cpus"] == 2.0
    assert box["memswap_limit"] == "1g" and box["pids_limit"] == 400
    assert box["read_only"] is True and box["cap_drop"] == ["ALL"] and box["mem_limit"] == "1g"
    assert box["tmpfs"] == ["/tmp:size=3g,mode=1777"]  # 512m made the renderer refuse every scene (server probe)
    assert [n for n, s in compose["services"].items() if "scenes" in (s.get("networks") or [])] == [
        "scene_render", "asset_gen"]
    assert "default" in compose["services"]["asset_gen"]["networks"]
    assert "\nUSER node\n" in (ROOT / "services/scene_render/Dockerfile").read_text(encoding="utf-8")
