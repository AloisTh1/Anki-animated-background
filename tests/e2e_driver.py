"""Drives a real, throwaway Anki. Started by tests/e2e.sh, never installed."""

import sys
import faulthandler
import importlib
import json
import os
import time
import traceback
from pathlib import Path

from aqt import gui_hooks, mw
from aqt.qt import QApplication, QDialog, QFileDialog, QMenu, QMessageBox, QPushButton, QTextBrowser, QTimer

OUT = os.environ["BG_OUT"]
MEDIA = os.environ["BG_MEDIA"]
RED, GREEN, BLUE = (254, 0, 0), (0, 255, 0), (0, 0, 254)

addon = importlib.import_module("AnkiAnimatedBackground").addon
player = addon.background_controller.native_video.player


def js(code):
    box = []
    mw.web.evalWithCallback(code, box.append)
    yield lambda: box
    return box[0]


def pause(s):
    end = time.time() + s
    yield lambda: time.time() > end


def wait(condition, what):
    end = time.time() + 15
    while not condition():
        assert time.time() < end, "timeout: " + what
        yield from pause(0.1)


def go(state):
    mw.moveToState(state)
    yield from pause(1)


def pixel(x=0.5, y=0.8):
    """What the user sees at this point of the main area, page included."""
    image = mw.grab().toImage()
    ratio = image.devicePixelRatio()
    area = mw.web.geometry()
    corner = mw.web.parentWidget().mapTo(mw, area.topLeft())
    color = image.pixelColor(
        int((corner.x() + area.width() * x) * ratio), int((corner.y() + area.height() * y) * ratio)
    )
    return color.red(), color.green(), color.blue()


def near(color, expected, tolerance=40):
    return all(abs(a - b) <= tolerance for a, b in zip(color, expected))


def colorful(color):
    return max(color) - min(color) > 60


def video_visible():
    return addon.background_controller.native_video.view.isVisible()


def open_settings():
    action = next(a for a in mw.form.menuTools.actions() if "Animated Background" in a.text())
    # The dialog blocks its caller, so the menu is used from outside this scenario.
    QTimer.singleShot(0, action.trigger)
    yield from wait(lambda: type(QApplication.activeModalWidget()).__name__ == "SettingsDialog", "settings window")
    return QApplication.activeModalWidget()


def message(text, button=None):
    """Waits for a message box with this text and answers it."""

    def box():
        return next(
            (w for w in QApplication.topLevelWidgets() if isinstance(w, QMessageBox) and w.isVisible()), None
        )

    yield from wait(box, f"message: {text}")
    found = box()
    assert text in found.text(), found.text()
    (found.button(button) if button else found.buttons()[0]).click()
    yield from pause(0.3)


def pick(dialog, name):
    index = next(i for i in range(dialog.media_selector.count()) if name in dialog.media_selector.itemText(i))
    dialog.media_selector.setCurrentIndex(index)
    yield from pause(1)


def reset_button(slider):
    return slider.parentWidget().parentWidget().findChild(QPushButton, "smallResetButton")


def settings():
    n = mw.col.new_note(mw.col.models.by_name("Basic"))
    n["Front"], n["Back"] = "question", "answer"
    mw.col.add_note(n, 1)
    assert not video_visible(), "nothing is chosen yet"

    # Every included background plays on the deck list, before anything is saved.
    d = yield from open_settings()
    d.news_button.click()
    news = next(w for w in d.findChildren(QDialog) if w.isVisible())
    assert "Show GIFs from your own folder" in news.findChild(QTextBrowser).toPlainText()
    yield from pause(0.3)
    d.grab().save(f"{os.environ['BG_OUT']}/settings.png")
    news.grab().save(f"{os.environ['BG_OUT']}/news.png")
    news.close()
    included = [d.media_selector.itemText(i) for i in range(1, d.media_selector.count())]
    assert len(included) == 4, included
    for name in included:
        yield from pick(d, name)
        d.opacity_slider.setValue(100)
        yield from wait(lambda: player.position() > 200, f"{name} plays")
        yield from wait(lambda: near_video_frame(), f"{name} is on screen")
    mw.grab().save(f"{OUT}/included.png")
    print("included:", included)

    # Closing the window without saving puts everything back.
    d.reject()
    yield from pause(0.5)
    assert not video_visible(), "still playing after closing without saving"
    assert not addon.config.config_path.exists() or not saved()["media"]["selected_file"]

    # My own folder: GIF, WebM and MP4, but nothing else.
    d = yield from open_settings()
    Path(MEDIA, "notes.txt").write_text("not a background")
    QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: MEDIA)
    QTimer.singleShot(0, d.choose_folder_button.click)
    yield from message("Loaded 4 media file(s)")
    names = [d.media_selector.itemText(i) for i in range(d.media_selector.count())]
    assert names == ["None", "broken.mp4", "colors.mp4", "colors.webm", "flash.gif"], names

    # A file that can't be played must not block the next one.
    yield from pick(d, "broken.mp4")
    assert not video_visible()
    d.opacity_slider.setValue(100)
    for name in "colors.mp4", "colors.webm":
        yield from pick(d, name)
        for color in RED, GREEN, BLUE, RED:
            yield from wait(lambda: near(pixel(), color), f"{name} shows {color} and loops, not {pixel()}")
    mw.grab().save(f"{OUT}/video.png")

    yield from pick(d, "flash.gif")
    assert (yield from js("document.getElementById('animated-background-media').naturalWidth")) == 64, "GIF not loaded"
    for color in RED, BLUE, RED:
        yield from wait(lambda: near(pixel(), color), f"the GIF shows {color}, not {pixel()}")
    mw.grab().save(f"{OUT}/gif.png")
    d.opacity_slider.setValue(50)
    yield from wait(lambda: not near(pixel(), RED) and not near(pixel(), BLUE), "GIF opacity")
    d.opacity_slider.setValue(100)
    d.zoom_slider.setValue(150)
    d.blur_slider.setValue(5)
    yield from pause(0.5)
    style = yield from js(
        "(s => [s.transform, s.filter])(getComputedStyle(document.getElementById('animated-background-media')))"
    )
    assert style == ["matrix(1.5, 0, 0, 1.5, 0, 0)", "blur(5px)"], style
    d.zoom_slider.setValue(100)
    d.blur_slider.setValue(0)

    # Trim: only the green part plays.
    yield from pick(d, "colors.mp4")
    yield from wait(lambda: d.trim_end_slider.maximum() > 500, "duration")
    per_second = d.trim_end_slider.maximum() / 6
    d.trim_start_slider.setValue(int(2.3 * per_second))
    d.trim_end_slider.setValue(int(3.5 * per_second))
    yield from pause(0.5)
    positions = []
    for _ in range(30):
        positions.append(player.position())
        assert near(pixel(), GREEN), (pixel(), positions)
        yield from pause(0.1)
    assert any(b < a for a, b in zip(positions, positions[1:])), "the trimmed part must loop"

    # Opacity, zoom and blur change the picture, and each Reset restores its default.
    before = pixel()
    d.opacity_slider.setValue(30)
    yield from pause(0.5)
    assert not near(pixel(), before), "opacity"
    reset_button(d.opacity_slider).click()
    assert d.opacity_slider.value() == 35
    d.opacity_slider.setValue(100)

    def borders():
        return near(pixel(0.01, 0.8), (255, 255, 255)) or near(pixel(0.5, 0.99), (255, 255, 255))

    yield from pause(0.5)
    assert borders(), "the whole picture must be visible without zoom"
    d.zoom_slider.setValue(160)
    yield from pause(0.5)
    assert not borders(), "zoom must push the border out"
    reset_button(d.zoom_slider).click()
    yield from pause(0.5)
    assert d.zoom_slider.value() == 100 and borders()

    def shades():
        """Colors met while crossing the border: 2 or 3 when it is sharp."""
        across = {pixel(x / 200, 0.8) for x in range(60)} | {pixel(0.5, 1 - y / 200) for y in range(1, 60)}
        return len({c for c in across if not near(c, (255, 255, 255)) and not near(c, GREEN)})

    sharp = shades()
    d.blur_slider.setValue(20)
    yield from pause(0.5)
    blurred = shades()
    print("shades in the border: sharp", sharp, "blurred", blurred)
    assert blurred > sharp + 4, "blur"
    reset_button(d.blur_slider).click()
    assert d.blur_slider.value() == 0

    # Speed is measured, not read back.
    d.trim_start_slider.setValue(0)
    d.trim_end_slider.setValue(d.trim_end_slider.maximum())
    speeds = {}
    for rate in 50, 200:
        d.playback_rate_slider.setValue(rate)
        yield from pause(0.5)
        yield from wait(lambda: player.position() < 1000, "start of the loop")
        start, clock = player.position(), time.time()
        yield from pause(1.5)
        speeds[rate] = (player.position() - start) / 1000 / (time.time() - clock)
    print("measured speeds:", speeds)
    assert 0.35 < speeds[50] < 0.65 and 1.6 < speeds[200] < 2.4, speeds
    reset_button(d.playback_rate_slider).click()
    assert d.playback_rate_slider.value() == 100

    menu = QMenu(mw.web)
    menu.addAction("Entry")
    menu.resize(menu.sizeHint())
    assert menu.grab().toImage().pixelColor(menu.width() - 6, 6).alpha() == 255, "see-through right-click menu"

    assert player.audioOutput().isMuted(), "muted by default"
    d.muted_checkbox.click()
    yield from pause(0.3)
    assert not player.audioOutput().isMuted()
    d.muted_checkbox.click()
    yield from pause(0.3)
    assert player.audioOutput().isMuted()

    # Save, then each screen follows its own checkbox.
    d.save_settings_button.click()
    yield from pause(0.5)
    assert saved()["media"]["selected_file"] == "colors.mp4" and saved()["media"]["opacity"] == 1.0
    screens = {"deck_browser": "deckBrowser", "main_window": "overview", "reviewer": "review"}
    for only in screens:
        d = yield from open_settings()
        for key, box in d.target_checkboxes.items():
            if box.isChecked() != (key == only):
                box.click()
        d.save_settings_button.click()
        yield from pause(0.3)
        for key, state in screens.items():
            yield from go(state)
            assert colorful(pixel()) == video_visible() == (key == only), (only, state, pixel(), video_visible())
    yield from go("review")
    assert "question" in (yield from js("document.getElementById('qa').innerText"))
    mw.reviewer._showAnswer()
    yield from pause(0.5)
    assert "answer" in (yield from js("document.getElementById('qa').innerText")) and colorful(pixel())
    mw.grab().save(f"{OUT}/review.png")

    # The switch at the top turns everything off, then on again.
    for expected in False, True:
        d = yield from open_settings()
        d.enabled_checkbox.click()
        d.save_settings_button.click()
        yield from pause(0.7)
        assert video_visible() == expected == colorful(pixel()), expected

    # The file is moved away: Anki goes on without a background, and it comes back with the file.
    Path(MEDIA, "colors.mp4").rename(Path(MEDIA, "moved.mp4"))
    yield from go("deckBrowser")
    yield from go("review")
    assert not video_visible() and "question" in (yield from js("document.getElementById('qa').innerText"))
    Path(MEDIA, "moved.mp4").rename(Path(MEDIA, "colors.mp4"))
    yield from go("deckBrowser")
    yield from go("review")
    assert video_visible()

    # An update of the add-on keeps the settings.
    before = saved()
    result = mw.addonManager.install(os.environ["BG_PACKAGE"])
    assert type(result).__name__ == "InstallOk", result
    assert saved() == before and before["targets"]["reviewer"]


def near_video_frame():
    """The included videos are dark in places, so look for any point that isn't the page's color."""
    return len({pixel(x / 10, y / 10) for x in range(1, 10, 2) for y in range(1, 10, 2)}) > 5


def saved():
    return json.loads(addon.config.config_path.read_text())


def restart():
    # Restarted after the update: the saved background is there without opening the settings.
    yield from go("review")
    yield from wait(lambda: any(near(pixel(), c) for c in (RED, GREEN, BLUE)), "background after a restart")

    # Reset is only applied by Save Settings.
    d = yield from open_settings()
    QTimer.singleShot(0, d.reset_addon_button.click)
    yield from message("Reset all settings", QMessageBox.StandardButton.Yes)
    yield from message("Reset staged")
    assert not video_visible()
    d.reject()
    yield from pause(0.5)
    assert video_visible() and saved()["media"]["selected_file"] == "colors.mp4"
    d = yield from open_settings()
    QTimer.singleShot(0, d.reset_addon_button.click)
    yield from message("Reset all settings", QMessageBox.StandardButton.Yes)
    yield from message("Reset staged")
    d.save_settings_button.click()
    yield from pause(0.5)
    assert not video_visible() and saved()["media"]["selected_file"] == ""
    assert Path(MEDIA, "colors.mp4").exists(), "Reset must never delete my own files"


def run():
    faulthandler.dump_traceback_later(110, exit=True, file=sys.__stderr__)  # a hang shows where it stopped
    part = os.environ["BG_PART"]
    gen, ready, busy = globals()[part](), [None], []

    def step():
        if busy:
            return
        busy.append(1)
        try:
            if ready[0] is None or ready[0]():
                ready[0] = next(gen)
        except StopIteration:
            print(f"E2E OK: {part}")
            os._exit(0)
        except BaseException:
            traceback.print_exc()
            mw.grab().save(f"{OUT}/failure.png")
            os._exit(1)
        finally:
            busy.clear()

    mw._bg_timer = t = QTimer(mw)
    t.timeout.connect(step)
    t.start(30)


gui_hooks.profile_did_open.append(lambda: QTimer.singleShot(2000, run))
