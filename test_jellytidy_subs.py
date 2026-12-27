"""Run: python3 test_jellytidy_subs.py
Uses temporary folders and generated audio only; never touches your own files."""
import array, contextlib, importlib.machinery, importlib.util, io, os, random, shutil, subprocess, sys, tempfile, time, unittest, wave, zipfile
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
SCRIPT = os.environ.get('JELLYTIDY_SUBS', str(Path(__file__).resolve().with_name('jellytidy-subs')))
loader = importlib.machinery.SourceFileLoader('jellytidy_subs', SCRIPT)
ss = importlib.util.module_from_spec(importlib.util.spec_from_loader('jellytidy_subs', loader))
loader.exec_module(ss)

LENGTH = 600
TEXT = '¿Qué dices? No sé que es lo que está en la casa'


DIALOGUE = {
    'en': "Where were you last night? I called three times. My phone was dead and I lost the keys. You always say that. "
          "We have to talk about the house before your sister gets here. Fine, but not in front of the kids.",
    'es': 'Dónde estabas anoche? Te llamé tres veces. Se me apagó el teléfono y perdí las llaves. Siempre dices lo mismo. '
          'Tenemos que hablar de la casa antes de que llegue tu hermana. Vale, pero no delante de los niños.',
    'pt': 'Onde é que você estava ontem à noite? Eu liguei três vezes. O meu telefone ficou sem bateria e perdi as chaves. Você diz sempre isso. '
          'Temos que falar da casa antes que a sua irmã chegue. Está bem, mas não na frente das crianças.',
    'fr': "Où est-ce que tu étais hier soir ? Je t'ai appelé trois fois. Mon téléphone était mort et j'ai perdu les clés. Tu dis toujours ça. "
          "Il faut qu'on parle de la maison avant que ta soeur arrive. D'accord, mais pas devant les enfants.",
    'it': 'Dove eri ieri sera? Ti ho chiamato tre volte. Il mio telefono era scarico e ho perso le chiavi. Dici sempre la stessa cosa. '
          'Dobbiamo parlare della casa prima che arrivi tua sorella. Va bene, ma non davanti ai bambini.',
    'de': 'Wo warst du gestern Abend? Ich habe dich dreimal angerufen. Mein Handy war leer und ich habe die Schlüssel verloren. Das sagst du immer. '
          'Wir müssen über das Haus reden, bevor deine Schwester kommt. Gut, aber nicht vor den Kindern.'}


def speech(seed):
    """Irregular (start, end) times, like dialogue."""
    r, t, out = random.Random(seed), 12.0, []
    while t < LENGTH - 12:
        d = r.uniform(0.8, 3)
        out.append((t, t + d))
        t += d + r.choice([0.2, 0.5, 1, 2, 5])
    return out


def srt(times, text=TEXT):
    def f(s):
        ms = round(s * 1000)
        return f'{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}'
    return ''.join(f'{i}\r\n{f(a)} --> {f(b)}\r\n{text}\r\n\r\n' for i, (a, b) in enumerate(times, 1))


def make_video(path, times, channels='stereo'):
    """Audio-only .mkv: loud during `times`, faint noise otherwise. In 5.1, a loud hum fills the other channels."""
    r, rate = random.Random(1), 8000
    noise = [r.randint(-9000, 9000) for _ in range(rate)]
    pcm = array.array('h', (v // 300 for _ in range(LENGTH) for v in noise))
    for a, b in times:
        for i in range(int(a * rate), int(b * rate)):
            pcm[i] = noise[i % rate]
    wav = path.with_suffix('.wav')
    with wave.open(str(wav), 'wb') as w:
        w.setparams((1, 2, rate, 0, 'NONE', ''))
        w.writeframes(pcm.tobytes())
    af = 'pan=stereo|c0=c0|c1=c0' if channels == 'stereo' else 'aresample=48000,pan=5.1|FC=c0|FL=0*c0|FR=0*c0|LFE=0*c0|BL=0*c0|BR=0*c0'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', wav, '-af', af, '-c:a', 'pcm_s16le' if channels == 'stereo' else 'ac3', path], check=True)
    wav.unlink()


@unittest.skipUnless(shutil.which('ffmpeg'), 'needs ffmpeg')
class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        t = tempfile.TemporaryDirectory()
        cls.addClassCleanup(t.cleanup)
        cls.made, cls.times = Path(t.name) / 'v.mkv', speech(7)
        make_video(cls.made, cls.times)

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root, self.down = Path(t.name).resolve() / 'Media', Path(t.name).resolve() / 'Downloads'
        self.season = self.root / 'Shows/The Show/Season 01'
        self.season.mkdir(parents=True)
        self.down.mkdir()
        self.configure('es')
        self.video = self.season / 'The.Show.S01E01.1080p-GRP.mkv'
        shutil.copy(self.made, self.video)
        self.out = self.video.with_name(self.video.stem + '.es.srt')

    def configure(self, language):
        for d in 'Downloads', 'Movies':
            (self.root / d).mkdir(exist_ok=True)
        self.config = self.down.with_name('config.ini')
        self.config.write_text(f'[jellytidy]\ndownloads = {self.root}/Downloads\nshows = {self.root}/Shows\nmovies = {self.root}/Movies\n'
                               f'subtitle_zips = {self.down}\nsubtitle_language = {language}\n', encoding='utf-8')

    def zip(self, files, name='The Show S01.zip'):
        with zipfile.ZipFile(self.down / name, 'w') as z:
            for n, data in files.items():
                z.writestr(n, data if isinstance(data, bytes) else data.encode('cp1252'))
        return self.down / name

    def run_it(self, *args):
        out, argv = io.StringIO(), sys.argv
        sys.argv = ['jellytidy-subs', '--config', str(self.config), *map(str, args)]
        try:
            with contextlib.redirect_stdout(out):
                ss.main()
        finally:
            sys.argv = argv
        return out.getvalue()

    def assertSynced(self, within=0.15):
        got = ss.cues(self.out.read_text(encoding='utf-8'))
        self.assertEqual(len(got), len(self.times))
        for (a, _), (b, _) in zip(got, self.times):
            self.assertAlmostEqual(a + ss.LEAD, b, delta=within)

    def assertNothingAdded(self, reason, *args):
        self.assertIn(reason, self.run_it(*args))
        self.assertEqual([f for f in self.root.rglob('*') if f.is_file() and f not in self.keep], [])

    @property
    def keep(self):
        return [self.video]


SUB = 'the.show.S01E01.OTHER.srt'
moved = lambda times, by: [(a + by, b + by) for a, b in times]


class Timing(Base):
    def test_constant_shift_from_downloads(self):
        z = self.zip({SUB: srt(moved(self.times, -7.4))})
        before = z.read_bytes()
        self.assertIn('Added 1', self.run_it())
        self.assertSynced()
        self.assertEqual(z.read_bytes(), before)
        self.assertIn('¿Qué dices?', self.out.read_text(encoding='utf-8'))

    def test_shift_that_changes_mid_episode(self):
        half = len(self.times) // 2
        self.zip({SUB: srt(moved(self.times[:half], -6.6) + moved(self.times[half:], -8.2))})
        self.assertRegex(self.run_it(), r', then \+8\.[01]')
        got = ss.cues(self.out.read_text(encoding='utf-8'))
        off = sorted(abs(a + ss.LEAD - b) for (a, _), (b, _) in zip(got, self.times))
        self.assertLess(off[int(len(off) * 0.95)], 0.15)

    def test_other_frame_rate(self):
        self.zip({SUB: srt([(a * 24 / 25, b * 24 / 25) for a, b in self.times])})
        self.assertIn('speed x1.04', self.run_it())
        self.assertSynced(0.6)

    def test_other_frame_rate_and_ad_breaks(self):
        third, rate = len(self.times) // 3, 25 / 23.976
        shifted = [((a - by) / rate, (b - by) / rate) for i, (a, b) in enumerate(self.times) for by in [2.8 + 3 * min(i // third, 2)]]
        self.zip({SUB: srt(shifted)})
        self.assertIn('speed x1.04', self.run_it())
        got = ss.cues(self.out.read_text(encoding='utf-8'))
        off = sorted(abs(a + ss.LEAD - b) for (a, _), (b, _) in zip(got, self.times))
        self.assertLess(off[int(len(off) * 0.9)], 0.6)

    def test_nearby_max(self):
        run = [5, 1, 0, 0, 7, 0, 0, 0, 2]
        self.assertEqual(ss.nearby_max(run, 2), [5, 5, 7, 7, 7, 7, 7, 2, 2])

    def test_already_in_sync(self):
        self.zip({SUB: srt(self.times)})
        self.run_it()
        self.assertSynced()

    def test_surround_uses_centre_channel(self):
        make_video(self.video, self.times, '5.1')
        self.zip({SUB: srt(moved(self.times, 3))})
        self.run_it()
        self.assertSynced()

    def test_best_version_wins(self):
        self.zip({'The.Show.S01E01.A.srt': srt(speech(99)), 'The.Show.S01E01.B.srt': srt(moved(self.times, 5))})
        self.assertIn('from The.Show.S01E01.B.srt', self.run_it())
        self.assertSynced()

    def test_retime_changes_only_times(self):
        text = '1\n00:00:01,000 --> 00:00:03,000\nA las 00:00:09\n\n2\n00:00:03,000 --> 00:00:04,000 X1:5\nB\n'
        self.assertEqual(ss.retime(text, 1, [(0, 0.5), (1, -0.5)]),
                         '1\n00:00:01,500 --> 00:00:02,500\nA las 00:00:09\n\n2\n00:00:02,500 --> 00:00:03,500 X1:5\nB\n')
        self.assertIn('00:00:00,000 --> 00:00:01,000', ss.retime(text, 1, [(0, -2)]))


class Finding(Base):
    def test_loose_srt_and_name_from_zip(self):
        f = self.down / SUB
        f.write_bytes(srt(self.times).encode())
        self.assertIn('Added 0', self.run_it())  # loose files only when named
        self.assertIn('Added 1', self.run_it(f))
        self.out.unlink()
        self.assertIn('Added 1', self.run_it(self.zip({'S01E01.srt': srt(self.times)}, 'The Show S01 - [x].zip')))

    def test_other_language(self):
        self.configure('en')
        self.zip({SUB: srt(moved(self.times, 4), DIALOGUE['en']), 'the.show.S01E01.ES.srt': srt(self.times)})
        out = self.run_it()
        self.assertIn('Added 1', out)
        self.assertIn('not in the chosen language (en)', out)
        self.assertFalse(self.out.exists())
        self.out = self.video.with_name(self.video.stem + '.en.srt')
        self.assertSynced()
        self.assertIn('already have subtitles (en)', self.run_it())

    def test_every_language_told_apart(self):
        self.assertEqual(set(DIALOGUE), set(ss.COMMON))
        self.assertEqual(set(ss.COMMON), set(ss.jellytidy.LANGUAGES))
        for spoken, text in DIALOGUE.items():
            for language in ss.COMMON:
                with self.subTest(spoken=spoken, language=language):
                    self.assertEqual(ss.is_language(text, language), spoken == language)

    def test_unsupported_languages_match_nothing(self):
        for text in ('Gdzie byłeś wczoraj? To nie ma sensu. Muszę iść do domu i do pracy. My to wiemy. Co to jest?',
                     'Kde jsi byl včera? To je dobrý. Musím jít do práce a do města. My to víme. Co to je?',
                     'Waar was je gisteren? Ik heb het niet gezien. We moeten naar huis en dat is goed.'):
            for language in ss.COMMON:
                with self.subTest(text, language=language):
                    self.assertFalse(ss.is_language(text, language))

    def test_encodings(self):
        for enc in 'utf-8', 'utf-8-sig', 'utf-16', 'cp1252':
            self.assertEqual(ss.decode('¿Qué?'.encode(enc)), '¿Qué?')


class Safety(Base):
    def test_dry_run(self):
        self.zip({SUB: srt(self.times)})
        self.assertNothingAdded('Would add 1', '--dry-run')

    def test_wrong_episode(self):
        self.zip({SUB: srt(speech(99))})
        self.assertNothingAdded("doesn't match the audio")

    def test_not_spanish(self):
        self.zip({SUB: srt(self.times, 'What is that? You and the dog')})
        self.assertNothingAdded('not in the chosen language')

    def test_few_lines(self):
        self.zip({SUB: srt(self.times[:5])})
        self.assertNothingAdded('too few lines')

    def test_silent_video(self):
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'anullsrc=d=60', self.video], check=True)
        self.zip({SUB: srt(self.times)})
        self.assertNothingAdded('silent')

    def test_no_such_episode_or_show(self):
        z = self.zip({'The.Show.S01E02.srt': srt(self.times), 'Other.S01E01.srt': srt(self.times)})
        self.assertNothingAdded('Added 0 subtitle(s).\n')  # silent when only scanning Downloads
        self.assertNothingAdded('no matching episode', z)

    def test_existing_spanish_is_kept(self):
        self.zip({SUB: srt(self.times)})
        for tag in '.es.srt', '.spa.srt', '.es.ass':
            with self.subTest(tag):
                f = self.video.with_name(self.video.stem + tag)
                f.write_text('mine')
                self.assertIn('1 episode(s) already have', self.run_it())
                self.assertEqual(f.read_text(), 'mine')
                self.assertEqual(len(list(self.season.iterdir())), 2)
                f.unlink()

    def test_forced_or_english_does_not_block(self):
        self.zip({SUB: srt(self.times)})
        for tag in '.es.forced.srt', '.en.srt':
            self.video.with_name(self.video.stem + tag).write_text('x')
        self.assertIn('Added 1', self.run_it())

    def test_subtitles_inside_the_video(self):
        (self.down / 'inside.srt').write_text('1\n00:00:01,000 --> 00:00:02,000\nHola\n')
        self.zip({SUB: srt(self.times)})
        for language, disposition, want in ('spa', '0', 'already have'), ('eng', '0', 'Would add 1'), ('spa', 'forced', 'Would add 1'):
            with self.subTest(language=language, disposition=disposition):
                subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', self.made, '-i', self.down / 'inside.srt', '-map', '0', '-map', '1',
                                '-c', 'copy', '-metadata:s:s:0', f'language={language}', '-disposition:s:0', disposition, self.video], check=True)
                self.assertIn(want, self.run_it('--dry-run'))

    def test_too_far_off(self):
        self.zip({SUB: srt(moved(self.times, 59.5))})
        self.assertNothingAdded('more than 60 seconds off')

    def test_named_files_that_cannot_be_used(self):
        (self.down / 'notes.txt').write_text('x')
        self.assertNothingAdded('LEFT   notes.txt\n         not a .zip or .srt file', self.down / 'notes.txt')
        self.assertNothingAdded('no .srt subtitles in it', self.zip({'readme.txt': 'x'}))
        self.assertNothingAdded('cannot tell which show', self.zip({'subtitle.srt': srt(self.times)}, 'x.zip'))

    def test_broken_zip(self):
        (self.down / 'bad.zip').write_text('no')
        self.assertNothingAdded('Added 0')
        self.assertNothingAdded('LEFT   bad.zip', self.down / 'bad.zip')

    def test_interrupting_stops_the_remaining_videos(self):
        for number in range(10, 30):
            (self.season / f'The.Show.S01E{number}.mkv').write_text('x')
        self.zip({f'The.Show.S01E{number}.srt': srt(self.times) for number in range(10, 30)})
        started = []

        def interrupted(video, language):
            started.append(video)
            time.sleep(0.05)
            raise KeyboardInterrupt

        with mock.patch.object(ss, 'has_subtitles', interrupted), self.assertRaises(KeyboardInterrupt):
            self.run_it()
        self.assertLess(len(started), 20)

    def test_second_run_changes_nothing(self):
        self.zip({SUB: srt(self.times)})
        self.run_it()
        before = self.out.stat().st_mtime_ns
        self.assertIn('Added 0', self.run_it())
        self.assertEqual(self.out.stat().st_mtime_ns, before)


if __name__ == '__main__':
    unittest.main()
