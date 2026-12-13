import importlib.util
import unittest
from pathlib import Path
import tempfile
class Boot(unittest.TestCase):
    def test_sandbox_guard(self):
        import bridge
        item=dict(Name='/hotel-phone-lab-phone-1',Config={'Labels':{'com.docker.compose.project':'hotel-phone-lab','com.docker.compose.service':'phone'}},HostConfig={'PortBindings':{'5060/udp':[dict(HostIp='127.0.0.1',HostPort='5070')]}})
        bridge.validate_inspect(item)
        item['HostConfig']['PortBindings']['5060/udp'][0]['HostIp']='0.0.0.0'
        with self.assertRaises(RuntimeError):bridge.validate_inspect(item)
    def test_one_live_process_per_workdir(self):
        self.assertIsNotNone(importlib.util.find_spec("launch"),"No launcher")
        from launch import lock_lab
        with tempfile.TemporaryDirectory() as tmp:
            with lock_lab(Path(tmp)):
                with self.assertRaises(RuntimeError):
                    with lock_lab(Path(tmp)):self.fail("Second lab entered")
            with lock_lab(Path(tmp)):pass
    def test_guest_payload_does_not_change_config(self):
        from bridge import rules
        with self.assertRaises(ValueError):
            rules('unsafe host')
    def test_corrupted_archive_prevents_startup(self):
        self.assertIsNotNone(importlib.util.find_spec("launch"),"No launcher")
        from launch import integrity
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)
            (path/'SHA256SUMS.txt').write_text('0'*64+'  voice.pack\n')
            (path/'voice.pack').write_bytes(b'changed')
            with self.assertRaises(RuntimeError):integrity(path)
