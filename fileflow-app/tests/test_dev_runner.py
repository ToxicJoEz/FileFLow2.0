import importlib.util
import io
import os
from pathlib import Path
import threading
import unittest
from unittest.mock import Mock, patch

APP = Path(__file__).resolve().parents[1] if Path(__file__).parent.name == 'tests' else Path(__file__).resolve().parent / 'candidate'
spec = importlib.util.spec_from_file_location('startup_dev_under_test', APP / 'dev.py')
dev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dev)


class DevRunnerTests(unittest.TestCase):
    def server(self, url='http://127.0.0.1:5174/'):
        server=Mock(pid=12345)
        server.stdout=io.StringIO('__FILEFLOW_READY__{"url":"'+url+'"}\n')
        server.poll.return_value=None
        return server

    def test_actual_free_port_is_passed_to_desktop_and_only_owned_server_is_stopped(self):
        server=self.server()
        with patch.object(dev.Path,'exists',return_value=True), patch.object(dev.subprocess,'Popen',return_value=server) as popen, patch.object(dev.subprocess,'call',return_value=0) as call, patch.object(dev.subprocess,'run') as run:
            self.assertEqual(dev.main(),0)
        self.assertTrue(popen.call_args.args[0][1].endswith('dev-server.mjs'))
        self.assertEqual(call.call_args.kwargs['env']['FILEFLOW_DEV_URL'],'http://127.0.0.1:5174')
        if os.name=='nt':
            self.assertEqual(run.call_args.args[0],['taskkill','/PID','12345','/T','/F'])
        server.wait.assert_called_once()

    def test_failed_frontend_does_not_launch_desktop_or_kill_other_servers(self):
        server=self.server();server.stdout=io.StringIO('startup error\n');server.poll.return_value=1
        with patch.object(dev.Path,'exists',return_value=True), patch.object(dev.subprocess,'Popen',return_value=server), patch.object(dev.subprocess,'call') as call, patch.object(dev.subprocess,'run') as run:
            self.assertEqual(dev.main(),1)
        call.assert_not_called();run.assert_not_called()

    def test_missing_node_reports_failure(self):
        with patch.object(dev.Path,'exists',return_value=True), patch.object(dev.subprocess,'Popen',side_effect=FileNotFoundError('node')):
            self.assertEqual(dev.main(),1)

    def test_untrusted_ready_url_is_rejected(self):
        ready=threading.Event();state={}
        dev.read_server_output(io.StringIO('__FILEFLOW_READY__{"url":"https://example.com/"}\n'),state,ready)
        self.assertEqual(state,{});self.assertTrue(ready.is_set())

    def test_frontend_timeout_stops_only_our_process(self):
        server=self.server()
        ready=Mock();ready.wait.return_value=False
        with patch.object(dev.Path,'exists',return_value=True), patch.object(dev.threading,'Event',return_value=ready), patch.object(dev.threading,'Thread'), patch.object(dev.subprocess,'Popen',return_value=server), patch.object(dev.subprocess,'call') as call, patch.object(dev.subprocess,'run') as run:
            self.assertEqual(dev.main(),1)
        call.assert_not_called()
        if os.name=='nt':self.assertIn('12345',run.call_args.args[0])

    def test_unicode_vite_output_does_not_crash_windows_console(self):
        output=io.BytesIO()
        console=io.TextIOWrapper(output,encoding='ascii',errors='strict')
        server=self.server()
        server.stdout=io.StringIO('Unicode arrow: \u279c\n__FILEFLOW_READY__{"url":"http://127.0.0.1:5174/"}\n')
        with patch.object(dev.sys,'stdout',console),patch.object(dev.Path,'exists',return_value=True),patch.object(dev.subprocess,'Popen',return_value=server),patch.object(dev.subprocess,'call',return_value=0),patch.object(dev.subprocess,'run'):
            self.assertEqual(dev.main(),0)
        console.flush()
        self.assertIn(b'Unicode arrow: ?',output.getvalue())
        console.detach()

    def test_main_uses_the_selected_url(self):
        spec=importlib.util.spec_from_file_location('startup_main_under_test',APP/'main.py')
        main=importlib.util.module_from_spec(spec);spec.loader.exec_module(main)
        with patch.dict(os.environ,{'FILEFLOW_DEV':'true','FILEFLOW_DEV_URL':'http://127.0.0.1:5174'}),patch.object(main,'wait_for_dev_server',return_value=True) as wait:
            self.assertEqual(main.get_entry_url(),'http://127.0.0.1:5174')
        wait.assert_called_once_with('http://127.0.0.1:5174')



if __name__=='__main__':unittest.main()
