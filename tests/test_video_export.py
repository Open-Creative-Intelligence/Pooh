import json,os,shutil,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from starlette.testclient import TestClient
from spatial_harness.app.video_export import encode_mp4
from spatial_harness.app.workbench import create_app

FFMPEG=os.getenv('FFMPEG_BIN') or shutil.which('ffmpeg') or 'ffmpeg'
FFPROBE=os.getenv('FFPROBE_BIN') or shutil.which('ffprobe') or 'ffprobe'
class VideoExportTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
    def tearDown(self):self.temp.cleanup()
    def video(self):
        ffmpeg=os.environ.get('FFMPEG_BIN') or shutil.which('ffmpeg') or FFMPEG
        if not Path(ffmpeg).is_file():self.skipTest('ffmpeg unavailable')
        source=self.root/'test.webm'
        subprocess.run([ffmpeg,'-v','error','-f','lavfi','-i','testsrc=size=65x49:rate=6','-t','0.5','-c:v','libvpx-vp9','-pix_fmt','yuv444p','-y',str(source)],check=True)
        return source.read_bytes(),ffmpeg
    def test_actual_mp4_container_codec_and_even_dimensions(self):
        raw,ffmpeg=self.video();result=encode_mp4(raw,directory=self.root/'exports',ffmpeg=ffmpeg)
        self.assertEqual(result.read_bytes()[4:8],b'ftyp')
        probe=os.environ.get('FFPROBE_BIN') or shutil.which('ffprobe') or FFPROBE
        if Path(probe).is_file():
            data=json.loads(subprocess.check_output([probe,'-v','error','-show_streams','-of','json',str(result)]))['streams'][0]
            self.assertEqual(data['codec_name'],'h264');self.assertEqual(data['width'],66);self.assertEqual(data['height'],50);self.assertEqual(data['pix_fmt'],'yuv420p')
    def test_invalid_input_and_failed_encode_cleanup(self):
        with self.assertRaises(ValueError):encode_mp4(b'not a movie',directory=self.root)
        with self.assertRaises(ValueError):encode_mp4(b'\x1aE\xdf\xa3bad',directory=self.root,ffmpeg='/bin/false')
        self.assertEqual(list(self.root.iterdir()),[])
    def test_http_auth_download_and_cleanup(self):
        raw,ffmpeg=self.video();exports=self.root/'exports'
        with patch.dict(os.environ,{'FFMPEG_BIN':ffmpeg,'SPATIAL_EXPORT_ROOT':str(exports)}),TestClient(create_app(self.root/'projects')) as client:
            self.assertEqual(client.post('/api/export/mp4',content=raw).status_code,403)
            headers={'x-workbench-token':client.get('/api/bootstrap').json()['token']}
            response=client.post('/api/export/mp4',content=raw,headers=headers)
            self.assertEqual(response.status_code,200,response.text[:100] if response.status_code!=200 else '')
            self.assertEqual(response.headers['content-type'],'video/mp4');self.assertIn('.mp4',response.headers['content-disposition']);self.assertEqual(response.content[4:8],b'ftyp');self.assertEqual(list(exports.iterdir()),[])

    def test_saved_movie_download_uses_attachment_filename(self):
        app=create_app(self.root/'projects')
        with TestClient(app) as client:
            project=app.state.store.create('download test')
            app.state.store.ws(project['id']).path('work/comparison.mp4').write_bytes(b'\x00\x00\x00\x18ftypisom')
            url='/api/projects/'+project['id']+'/files/work/comparison.mp4'
            inline=client.get(url);download=client.get(url+'?download=1')
            self.assertNotIn('content-disposition',inline.headers)
            self.assertEqual(download.status_code,200);self.assertIn('attachment',download.headers['content-disposition']);self.assertIn('comparison.mp4',download.headers['content-disposition'])
