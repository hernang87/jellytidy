"""Run: python3 test_jellytidy.py
Uses temporary folders only; never touches your own files."""
import contextlib, importlib.machinery, importlib.util, io, os, shutil, subprocess, sys, tempfile, unicodedata, unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
SCRIPT = os.environ.get('JELLYTIDY', str(Path(__file__).resolve().with_name('jellytidy')))
loader = importlib.machinery.SourceFileLoader('jellytidy', SCRIPT)
sb = importlib.util.module_from_spec(importlib.util.spec_from_loader('jellytidy', loader))
loader.exec_module(sb)


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.base = Path(t.name).resolve()
        self.root = self.base / 'Downloads'
        self.configure()
        self.settle, sb.SETTLE = sb.SETTLE, 0  # test files are brand new
        self.addCleanup(lambda: setattr(sb, 'SETTLE', self.settle))

    def configure(self, make=True, **changes):
        s = {'downloads': self.root, 'shows': self.root / 'Shows', 'movies': self.root / 'Películas', 'subtitle_language': 'es', **changes}
        for k in ('downloads', 'shows', 'movies') if make else ():
            s[k].mkdir(parents=True, exist_ok=True)
        self.config = self.base / 'config.ini'
        self.config.write_text('[jellytidy]\n' + ''.join(f'{k} = {v}\n' for k, v in s.items()), encoding='utf-8')

    def add(self, *paths):
        for p in paths:
            f = self.root / p
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(p)

    def tree(self):
        return {sb.nfc(str(f.relative_to(self.root))): f.read_text() for f in self.root.rglob('*') if f.is_file()}

    def run_it(self, *flags):
        out, argv = io.StringIO(), sys.argv
        sys.argv = ['jellytidy', '--config', str(self.config), *flags]
        try:
            with contextlib.redirect_stdout(out):
                sb.main()
        finally:
            sys.argv = argv
        return out.getvalue()

    def check(self, src, dst):
        self.add(src)
        self.run_it()
        self.assertEqual(self.tree(), {dst: src})


class Naming(unittest.TestCase):
    def test_episode_numbers(self):
        for name, want in {'Show.S02E01.1080p.mkv': (2, 1), 'show s2 e3.mkv': (2, 3), 'Show 1x02.mkv': (1, 2),
                           'Show Season 3 Episode 4.mkv': (3, 4), 'Show Temporada 1 Capitulo 5.mkv': (1, 5),
                           'Show [Cap.102].avi': (1, 2), 'Show.S01E01E02.mkv': (1, 1)}.items():
            with self.subTest(name):
                self.assertEqual(sb.episode(name)[:2], want)

    def test_movies_are_not_episodes(self):
        for name in ('Dune.2021.1920x1080.mkv', 'Dune.2021.DDP5.1x264.mkv', 'Se7en.1995.mkv', '2012.2009.mkv'):
            with self.subTest(name):
                self.assertIsNone(sb.episode(name))

    def test_show_names(self):
        for raw, want in {'Tales.from.Harbor.': 'Tales from Harbor', '[Grp] Show Name - ': 'Show Name',
                          'Dark (2017) - ': 'Dark (2017)', 'Dark.2017.': 'Dark (2017)', '1923.': '1923',
                          'the.bear.': 'The Bear', 'La Casa [HDTV][': 'La Casa'}.items():
            with self.subTest(raw):
                self.assertEqual(sb.show_name(raw), want)


class Shows(Base):
    def test_loose_episode(self):
        self.check('The.Bear.S01E02.1080p.mkv', 'Shows/The Bear/Season 01/The.Bear.S01E02.1080p.mkv')

    def test_whole_season_joins_existing_show(self):
        old = 'Shows/Tales from Harbor/Season 02/Tales.from.Harbor.S02E01.mp4'
        d = 'Tales.from.Harbor.S03.1080p.WEBRip.x265-GROUP'
        eps = [f'Tales.from.Harbor.S03E0{e}.1080p.WEBRip.x265-GROUP.mp4' for e in range(1, 9)]
        self.add(old, *(f'{d}/{e}' for e in eps))
        self.run_it()
        self.assertEqual(self.tree(), {old: old, **{f'Shows/Tales from Harbor/Season 03/{e}': f'{d}/{e}' for e in eps}})
        self.assertFalse((self.root / d).exists())  # emptied folder is tidied

    def test_case_and_year_match_existing_show(self):
        self.add('Shows/Tales from Harbor/Season 01/a.S01E01.mkv', 'tales.from.harbor.2022.S02E01.mkv')
        self.run_it()
        self.assertEqual([d.name for d in (self.root / 'Shows').iterdir()], ['Tales from Harbor'])

    def test_remakes_stay_separate(self):
        self.add('Shows/Dynasty (1981)/Season 01/x.S01E01.mkv', 'Dynasty.2017.S01E01.mkv')
        self.run_it()
        self.assertIn('Shows/Dynasty (2017)/Season 01/Dynasty.2017.S01E01.mkv', self.tree())

    def test_show_name_from_folder(self):
        self.check('Fargo Season 2/S02E03.mkv', 'Shows/Fargo/Season 02/S02E03.mkv')

    def test_show_name_from_nearest_named_folder(self):
        for folder, show in {'Fargo.S02E03.1080p': 'Fargo', 'Fargo': 'Fargo', 'The.Wire.S02/Season 2': 'The Wire'}.items():
            with self.subTest(folder):
                self.add(f'{folder}/S02E03.mkv')
                self.run_it()
                self.assertEqual(self.tree(), {f'Shows/{show}/Season 02/S02E03.mkv': f'{folder}/S02E03.mkv'})
                shutil.rmtree(self.root / 'Shows' / show)

    def test_episode_without_any_show_name_is_left(self):
        self.add('S02E03.mkv')
        self.assertIn('LEFT   S02E03.mkv\n         cannot tell which show this is', self.run_it())
        self.assertEqual(set(self.tree()), {'S02E03.mkv'})

    def test_same_episode_twice_in_one_download(self):
        self.add('Show.S01/a/Show.S01E01.mkv', 'Show.S01/b/Show.S01E01.mkv')
        self.assertIn('LEFT   Show.S01/b/Show.S01E01.mkv\n         already exists', self.run_it('--dry-run'))
        self.assertIn('1 episode(s) already in your library', self.run_it())
        self.assertEqual(self.tree(), {'Shows/Show/Season 01/Show.S01E01.mkv': 'Show.S01/a/Show.S01E01.mkv',
                                       'Show.S01/b/Show.S01E01.mkv': 'Show.S01/b/Show.S01E01.mkv'})

    def test_two_subtitles_with_one_target_keep_the_second(self):
        d, n = 'Show.S01', 'Show.S01E01'
        self.add(f'{d}/{n}.mkv', f'{d}/Subs/{n}/2_Spanish.srt', f'{d}/Subs/{n}/3_Spanish.srt')
        self.assertIn('Moved 2 item(s).\n', self.run_it())
        self.assertEqual(self.tree()[f'{d}/Subs/{n}/3_Spanish.srt'], f'{d}/Subs/{n}/3_Spanish.srt')

    def test_only_chosen_subtitles_follow(self):
        d, n = 'Show.S01', 'Show.S01E01.1080p'
        self.add(f'{d}/{n}.mkv', f'{d}/Subs/{n}/{n}.eng.srt', f'{d}/Subs/{n}/3_Spanish.srt')
        self.run_it()
        self.assertEqual(set(self.tree()), {f'Shows/Show/Season 01/{n}.mkv', f'Shows/Show/Season 01/{n}.es.srt',
                                            f'{d}/Subs/{n}/{n}.eng.srt'})

    def test_other_subtitle_language(self):
        self.configure(subtitle_language='en')
        d, n = 'Show.S01', 'Show.S01E01.1080p'
        self.add(f'{d}/{n}.mkv', f'{d}/Subs/{n}/{n}.eng.forced.srt', f'{d}/Subs/{n}/3_Spanish.srt')
        self.run_it()
        self.assertEqual(set(self.tree()), {f'Shows/Show/Season 01/{n}.mkv', f'Shows/Show/Season 01/{n}.en.forced.srt',
                                            f'{d}/Subs/{n}/3_Spanish.srt'})

    def test_subtitle_tag(self):
        video = Path('/x/La.Casa.S01E01.1080p.mkv')
        for name, language, want in (
                ('La.Casa.S01E01.1080p.es-MX', 'es', '.es'), ('La.Casa.S01E01.1080p.pt-BR', 'pt', '.pt'),
                ('La.Casa.S01E01.1080p.es.forced', 'es', '.es.forced'), ('La.Casa.S01E01.es', 'es', '.es'),
                ('La.Casa.S01E01.es-419', 'es', '.es'), ('La.Casa.S01E01.de.forced', 'de', '.de.forced'),
                ('La.Casa.S01E01.fre', 'fr', '.fr'), ('La.Casa.S01E01.ger', 'de', '.de'), ('2_English', 'en', '.en'),
                ('S01E01.La.Casa.de.Papel', 'de', None), ('S01E01.Say.it.Loud', 'it', None), ('S01E01.Hecho.por.Ana', 'pt', None),
                ('La.Casa.S01E01.1080p.eng', 'es', None)):
            with self.subTest(name):
                self.assertEqual(sb.subtitle_tag(Path(f'/x/Subs/{name}.srt'), video, language), want)

    def test_english_only_subtitles_stay_behind(self):
        self.add('Show.S01/Show.S01E01.mkv', 'Show.S01/Subs/Show.S01E01/Show.S01E01.eng.srt')
        self.run_it()
        self.assertEqual(set(self.tree()), {'Shows/Show/Season 01/Show.S01E01.mkv', 'Show.S01/Subs/Show.S01E01/Show.S01E01.eng.srt'})

    def test_movie_nested_in_show_folder(self):
        m = 'Some Film (2026) [1080p]'
        self.add('Show.S01/Show.S01E01.mkv', f'Show.S01/{m}/Some.Film.2026.mp4')
        self.run_it()
        self.assertEqual(set(self.tree()), {'Shows/Show/Season 01/Show.S01E01.mkv', f'Películas/{m}/Some.Film.2026.mp4'})


class Movies(Base):
    def test_loose_movie(self):
        self.check('Dune.2021.1080p.mkv', 'Películas/Dune.2021.1080p.mkv')

    def test_movie_folder_moves_whole(self):
        self.add('Up (2009)/Up.mp4', 'Up (2009)/Subs/en.srt', 'Up (2009)/Extras/Making.mkv')
        self.run_it()
        self.assertEqual(set(self.tree()), {f'Películas/Up (2009)/{x}' for x in ('Up.mp4', 'Subs/en.srt', 'Extras/Making.mkv')})


class Safety(Base):
    def assertUntouched(self, reason, *flags):
        before = self.tree()
        self.assertIn(reason, self.run_it(*flags))
        self.assertEqual(self.tree(), before)

    def test_dry_run(self):
        self.add('Dune.2021.mkv', 'Show.S01E01.mkv')
        self.assertUntouched('Would move 2', '--dry-run')

    def test_never_overwrites(self):
        self.add('Dune.2021.mkv', 'Películas/Dune.2021.mkv', 'Show.S01E01.mkv', 'Shows/Show/Season 01/Show.S01E01.mkv')
        self.assertUntouched('already exists')
        self.assertUntouched('1 episode(s) already in your library')

    def test_one_partial_file_holds_whole_folder(self):
        self.add('Show.S01/Show.S01E01.mkv', 'Show.S01/Show.S01E02.mkv.part')
        self.assertUntouched('still downloading')

    def test_recently_changed(self):
        sb.SETTLE = 120
        self.add('Dune.2021.mkv')
        self.assertUntouched('min ago')

    def test_without_lsof(self):
        self.add('Dune.2021.mkv')
        with mock.patch.object(sb.subprocess, 'run', side_effect=FileNotFoundError):
            self.assertUntouched('lsof is not installed')

    def test_open_for_writing(self):
        self.add('Dune.2021.mkv')
        with open(self.root / 'Dune.2021.mkv', 'a'):
            self.assertUntouched('still writing')

    def test_missing_pieces(self):
        with open(self.root / 'Dune.2021.mkv', 'wb') as f:
            f.truncate(60_000_000)  # full size, no data
        out = self.run_it()
        self.assertIn('missing pieces', out)
        self.assertTrue((self.root / 'Dune.2021.mkv').exists())

    def test_unclear_items_are_left(self):
        for path, why in {'Anime S01/Anime - 01.mkv': 'looks like a TV show', 'Mystery.mkv': 'no year',
                          'Pack.2020/a.rar': 'extract it first', 'Show (2022)/Extras/Bloopers.mkv': 'only extras'}.items():
            with self.subTest(path):
                self.add(path)
                self.assertUntouched(why)

    def test_second_run_changes_nothing(self):
        self.add('Show/Show.S01E01.mkv', 'Show/Extras/Bloopers.mkv', 'Show/Sample/sample.mkv', 'Show/info.txt', 'Dune.2021.mkv')
        self.run_it()
        self.assertUntouched('Moved 0')
        self.assertEqual(len(self.tree()), 5)


class Config(Base):
    def assertRefused(self, reason, file=None):
        self.add('Dune.2021.mkv')
        before = sorted(self.base.rglob('*'))
        self.config = file or self.config
        with self.assertRaises(SystemExit) as e:
            self.run_it()
        self.assertIn(reason, str(e.exception.code))
        self.assertEqual(sorted(self.base.rglob('*')), before)

    def test_no_settings(self):
        self.assertRefused('No settings yet', self.base / 'none.ini')

    def test_sample_matches_example_file(self):
        self.assertEqual(sb.SAMPLE, Path(SCRIPT).with_name('config.example.ini').read_text(encoding='utf-8'))

    def test_unreadable_settings(self):
        for text, why in {'downloads = /x': 'Cannot read', '[other]\n': 'no [jellytidy] section', '[jellytidy]\n': 'downloads is missing',
                          '[jellytidy]\ndownloads = Here': 'full path'}.items():
            with self.subTest(why):
                self.config.write_text(text)
                self.assertRefused(why)

    def test_unsafe_folders(self):
        r = self.root
        for changes, why in (({'downloads': r / 'none'}, 'downloads folder not found'), ({'shows': r / 'none'}, 'shows folder not found'),
                             ({'movies': r / 'Shows'}, 'separate folders'), ({'movies': r / 'Shows/Movies'}, 'separate folders'),
                             ({'shows': r / 'Películas/Shows'}, 'separate folders'), ({'shows': r, 'movies': self.base / 'M'}, 'must not be the downloads'),
                             ({'movies': self.base, 'shows': r / 'Shows'}, 'separate folders'),
                             ({'shows': self.base / 'All', 'downloads': self.base / 'All/Down'}, 'or contain it'),
                             ({'subtitle_language': 'xx'}, 'one of: en, es')):
            with self.subTest(why, **changes):
                self.configure(make=not any(p == r / 'none' for p in changes.values()), **changes)
                self.assertRefused(why)

    def test_other_disk(self):
        real = Path.stat
        def stat(p, **kw):
            st = real(p, **kw)
            return mock.Mock(wraps=st, st_mode=st.st_mode, st_dev=-1) if p.name == 'Shows' else st
        with mock.patch.object(sb.Path, 'stat', stat), self.assertRaises(sb.SettingsError) as e:
            sb.Settings(self.config)
        self.assertIn('another disk', str(e.exception))

    def test_libraries_outside_downloads(self):
        self.configure(shows=self.base / '100% TV', movies=self.base / 'Films')
        self.add('Show.S01E01.mkv', 'Dune.2021.mkv')
        self.assertIn('Moved 2', self.run_it())
        self.assertTrue((self.base / '100% TV/Show/Season 01/Show.S01E01.mkv').exists())
        self.assertTrue((self.base / 'Films/Dune.2021.mkv').exists())
        self.add('Show.S01E01.mkv', 'Dune.2021.mkv')
        out = self.run_it()
        self.assertIn('already exists: ' + str(self.base / 'Films/Dune.2021.mkv'), out)
        self.assertIn('already in your library', out)

    def test_libraries_are_never_sorted(self):
        nfd = unicodedata.normalize('NFD', 'Películas')
        self.configure(shows=self.root / 'Media/TV', movies=self.root / 'Media' / nfd)
        self.add('Media/TV/Show/Season 01/Show.S01E01.mkv', f'Media/{nfd}/Dune.2021.mkv')
        before = self.tree()
        self.assertIn('Moved 0', self.run_it())
        self.assertEqual(self.tree(), before)

    @unittest.skipUnless(sys.platform == 'darwin', 'only macOS treats both spellings as one folder')
    def test_accent_spelling_differs_from_disk(self):
        (self.root / 'Películas').rmdir()
        (self.root / unicodedata.normalize('NFD', 'Películas')).mkdir()
        self.configure(make=False)
        self.add('Películas/Dune.2021.mkv')
        self.assertIn('Moved 0', self.run_it())


@unittest.skipUnless(shutil.which('ffmpeg'), 'needs ffmpeg')
class Tags(Base):
    """Uses tiny real videos with video, audio, two subtitles and chapters."""
    JUNK = 'GROUP.top | Show.S03E01.1080p.WEBRip.x265-GROUP.mkv'

    @classmethod
    def setUpClass(cls):
        t = tempfile.TemporaryDirectory()
        cls.addClassCleanup(t.cleanup)
        d = Path(t.name)
        (d / 's.srt').write_text('1\n00:00:00,000 --> 00:00:01,000\nHola\n')
        (d / 'c.txt').write_text(';FFMETADATA1\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=1000\ntitle=Intro\n')
        cls.made = {}
        for ext, sub in ('.mkv', 'srt'), ('.mp4', 'mov_text'):
            cls.made[ext] = d / f'v{ext}'
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=d=2:s=64x64:r=10', '-f', 'lavfi', '-i', 'sine=d=2',
                            '-i', d / 's.srt', '-i', d / 's.srt', '-i', d / 'c.txt', '-map', '0', '-map', '1', '-map', '2', '-map', '3',
                            '-map_chapters', '4', '-c:v', 'mpeg4', '-c:a', 'aac', '-c:s', sub, '-metadata', f'title={cls.JUNK}',
                            '-metadata:s:v:0', 'title=GROUP', '-metadata:s:a:0', 'language=eng', '-metadata:s:s:0', 'language=spa',
                            '-metadata:s:s:1', 'language=eng', '-metadata:s:s:1', 'title=SDH',
                            *(['-default_mode', 'passthrough', '-disposition:s', '0'] if ext == '.mkv' else []), cls.made[ext]], check=True)

    def video(self, path):
        f = self.root / path
        f.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(self.made[f.suffix], f)
        return f

    def assertFixed(self, f, season='3', ep='1'):
        info = sb.probe(f)
        t = sb.tags_of(info['format'])
        self.assertEqual((t.get('title', ''), t['show'], t['season_number'], t['episode_sort']), ('', 'Show', season, ep))
        orig = self.made[f.suffix]
        self.assertTrue(sb.same_content(sb.content(f, info), sb.content(orig, sb.probe(orig))))
        self.assertEqual([p for p in self.root.rglob(sb.TEMP + '*')], [])

    def test_episode_tags_fixed_and_content_identical(self):
        for ext in '.mkv', '.mp4':
            with self.subTest(ext):
                n = f'Show.S03E01.1080p-GROUP{ext}'
                src = self.video(f'Show.S03/{n}')
                self.assertIn('Fixed tags on 1', self.run_it())
                self.assertFixed(self.root / 'Shows/Show/Season 03' / n)
                self.assertFalse(src.exists())

    def test_subtitles_are_not_switched_on(self):
        self.video('Show.S03E01.mkv')
        self.assertIn('Fixed tags on 1', self.run_it())
        subs = [s for s in sb.probe(self.root / 'Shows/Show/Season 03/Show.S03E01.mkv')['streams'] if s['codec_type'] == 'subtitle']
        self.assertEqual([s['disposition']['default'] for s in subs], [0, 0])

    def test_group_name_removed_but_real_track_title_kept(self):
        self.video('Show.S03E01-GROUP.mkv')
        self.run_it()
        streams = sb.probe(self.root / 'Shows/Show/Season 03/Show.S03E01-GROUP.mkv')['streams']
        self.assertEqual([sb.tags_of(s).get('title') for s in streams], [None, None, None, 'SDH'])

    def test_fix_tags_on_library_then_leaves_it_alone(self):
        f = self.video('Shows/Show/Season 03/Show.S03E01.mkv')
        self.run_it()
        self.assertEqual(f.read_bytes(), self.made['.mkv'].read_bytes())  # only with the flag
        self.run_it('--fix-tags')
        self.assertFixed(f)
        inode = f.stat().st_ino
        self.assertNotIn('Fixed', self.run_it('--fix-tags'))
        self.assertEqual(f.stat().st_ino, inode)

    def test_movie_junk_title_cleared(self):
        self.video('Up (2009)/Up.2009.mkv')
        self.run_it()
        t = sb.tags_of(sb.probe(self.root / 'Películas/Up (2009)/Up.2009.mkv')['format'])
        self.assertFalse(t.get('title'))
        self.assertNotIn('show', t)

    def test_real_titles_are_kept(self):
        info = {'format': {'tags': {'title': 'A Real Title'}}, 'streams': []}
        self.assertEqual(sb.tag_changes(Path('Dune.2021.mkv'), info), [])

    def test_original_kept_when_copy_differs(self):
        self.video('Show.S03E01.mkv')
        real, calls = sb.content, []
        def differs(f, info):
            calls.append(f)
            return [len(calls)], *real(f, info)[1:]
        with mock.patch.object(sb, 'content', differs):
            self.assertIn('original was kept', self.run_it())
        f = self.root / 'Shows/Show/Season 03/Show.S03E01.mkv'
        self.assertEqual(f.read_bytes(), self.made['.mkv'].read_bytes())
        self.assertEqual(len(self.tree_names()), 1)

    def assertMovedWithOldTags(self, reason):
        self.video('Show.S03E01.mkv')
        self.assertIn(f'\n         tags not fixed: {reason}', self.run_it())
        moved = self.root / 'Shows/Show/Season 03/Show.S03E01.mkv'
        self.assertEqual(moved.read_bytes(), self.made['.mkv'].read_bytes())
        self.assertEqual(self.tree_names(), ['Show.S03E01.mkv'])

    def test_too_little_disk_space(self):
        with mock.patch.object(sb.shutil, 'disk_usage', return_value=mock.Mock(free=10)):
            self.assertMovedWithOldTags('not enough free disk space')

    def test_file_that_does_not_accept_tags(self):
        with mock.patch.object(sb, 'tag_changes', return_value=['-metadata', 'comment=x']):
            self.assertMovedWithOldTags('this file does not accept them')

    def test_ffmpeg_failure(self):
        with mock.patch.object(sb, 'tag_changes', return_value=['-no-such-option']):
            self.assertMovedWithOldTags('ffmpeg could not process this file')

    def test_what_counts_as_identical(self):
        a = ['0, 10, abc'], [('h264', 'und', {}, [])], [(0.0, 60.0, 'Intro'), (60.0, 90.0, 'End')]
        moved = lambda by: (a[0], a[1], [(s + by, e + by, t) for s, e, t in a[2]])
        self.assertTrue(sb.same_content(a, moved(0.023)))
        for b in (moved(0.5), (['0, 10, xyz'], *a[1:]), (a[0], [('h264', 'spa', {}, [])], a[2]), (*a[:2], a[2][:1]),
                  (*a[:2], [(0.0, 60.0, 'Other'), a[2][1]])):
            self.assertFalse(sb.same_content(a, b))

    def test_changed_subtitle_text_is_noticed(self):
        for ext, codec in ('.mkv', 'srt'), ('.mp4', 'mov_text'):
            with self.subTest(ext):
                (self.base / 'o.srt').write_text('1\n00:00:00,000 --> 00:00:01,000\nOtra\n')
                other = self.base / f'o{ext}'
                subprocess.run(['ffmpeg', '-v', 'error', '-i', self.made[ext], '-i', self.base / 'o.srt', '-map', '0:v', '-map', '0:a',
                                '-map', '1', '-map', '0:s:1', '-c', 'copy', '-c:s', codec, other], check=True)
                a, b = (sb.content(f, sb.probe(f))[0] for f in (self.made[ext], other))
                rows = [[line for line in h if line.startswith('2,')] for h in (a, b)]
                self.assertEqual([len(r) for r in rows], [1, 1])
                self.assertNotEqual(*rows)

    def test_still_sorts_without_ffmpeg(self):
        self.video('Show.S03E01.mkv')
        with mock.patch.object(sb, 'probe', side_effect=FileNotFoundError):
            self.assertIn('ffmpeg is not installed', self.run_it())
        self.assertEqual(self.tree_names(), ['Show.S03E01.mkv'])

    def test_dry_run_changes_no_tags(self):
        f = self.video('Shows/Show/Season 03/Show.S03E01.mkv')
        self.assertIn('WOULD FIX TAGS', self.run_it('--fix-tags', '--dry-run'))
        self.assertEqual(f.read_bytes(), self.made['.mkv'].read_bytes())

    def tree_names(self):
        return [f.name for f in self.root.rglob('*') if f.is_file()]


if __name__ == '__main__':
    unittest.main()
