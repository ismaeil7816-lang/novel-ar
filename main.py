import os, threading
from concurrent.futures import ThreadPoolExecutor

from kivy.app import App
from kivy.clock import Clock
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.spinner import Spinner
from kivy.uix.textinput import TextInput

import novel_dl as core


def out_root():
    try:
        from android.permissions import request_permissions, Permission
        request_permissions([Permission.WRITE_EXTERNAL_STORAGE,
                             Permission.READ_EXTERNAL_STORAGE])
        from android.storage import primary_external_storage_path
        p = os.path.join(primary_external_storage_path(), "Download", "NovelAR")
        os.makedirs(p, exist_ok=True)
        return p
    except Exception:
        p = os.path.join(App.get_running_app().user_data_dir, "NovelAR")
        os.makedirs(p, exist_ok=True)
        return p


class Root(BoxLayout):
    def __init__(self, **kw):
        super().__init__(orientation="vertical", padding=10, spacing=8, **kw)
        self.stop = threading.Event()
        self.url = TextInput(hint_text="Novel / chapter URL", multiline=False,
                             size_hint_y=None, height=90)
        self.mode = Spinner(text="toc", values=("toc", "next"),
                            size_hint_y=None, height=90)
        self.start = TextInput(text="1", hint_text="Start chapter", multiline=False,
                               input_filter="int", size_hint_y=None, height=90)
        self.count = TextInput(text="50", hint_text="Chapters count", multiline=False,
                               input_filter="int", size_hint_y=None, height=90)
        self.name = TextInput(text="novel", hint_text="Folder name", multiline=False,
                              size_hint_y=None, height=90)
        row = BoxLayout(size_hint_y=None, height=90, spacing=8)
        self.go = Button(text="Start", on_release=self.on_start)
        self.st = Button(text="Stop", on_release=lambda *_: self.stop.set())
        row.add_widget(self.go); row.add_widget(self.st)
        self.log = Label(text="", size_hint_y=None, halign="left", valign="top")
        self.log.bind(width=lambda *_: setattr(self.log, "text_size", (self.log.width, None)),
                      texture_size=lambda *_: setattr(self.log, "height", self.log.texture_size[1]))
        sv = ScrollView(); sv.add_widget(self.log)
        for w in (self.url, self.mode, self.start, self.count, self.name, row, sv):
            self.add_widget(w)

    def say(self, msg):
        Clock.schedule_once(lambda *_: setattr(self.log, "text", self.log.text + msg + "\n"))

    def on_start(self, *_):
        if not self.url.text.strip():
            return self.say("Enter a URL first")
        self.stop.clear()
        self.go.disabled = True
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        try:
            url, mode = self.url.text.strip(), self.mode.text
            start, count = int(self.start.text or 1), int(self.count.text or 20)
            outdir = os.path.join(out_root(), self.name.text.strip() or "novel")
            os.makedirs(outdir, exist_ok=True)
            workers = min((os.cpu_count() or 2) * 2, 8)
            self.say(f"Workers: {workers}\nSaving to: {outdir}")
            if mode == "toc":
                links = core.chapter_links(url)[start - 1:start - 1 + count]
                jobs = list(enumerate(links, start))
                self.say(f"Found {len(jobs)} chapters")
            else:
                jobs, u = [], url
                for i in range(start, start + count):
                    if self.stop.is_set(): break
                    jobs.append((i, u))
                    try: u = core.next_link(core.fetch(u), u)
                    except Exception: u = None
                    if not u: break
                self.say(f"Queued {len(jobs)} chapters")

            def work(i, u):
                if self.stop.is_set(): return i, "stopped"
                return core.process(i, u, outdir, "ar")

            with ThreadPoolExecutor(workers) as ex:
                for f in [ex.submit(work, i, u) for i, u in jobs]:
                    try:
                        i, s = f.result(); self.say(f"Chapter {i}: {s}")
                    except Exception as e:
                        self.say(f"Error: {e}")
            core.merge(outdir, "all.txt")
            self.say("Done. Merged file: all.txt")
        except Exception as e:
            self.say(f"Failed: {e}")
        finally:
            Clock.schedule_once(lambda *_: setattr(self.go, "disabled", False))


class NovelApp(App):
    title = "Novel AR"
    def build(self):
        return Root()


if __name__ == "__main__":
    NovelApp().run()
