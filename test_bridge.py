"""The only mutation permitted in the disposable Asterisk lab is our owned 708."""
import unittest
import importlib.util
import tempfile
from pathlib import Path
from unittest.mock import patch

class BridgeSafety(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec("bridge"),"No isolated route")
        import bridge
        self.b=bridge
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.table={}
        self.log=[]
        self.broken=False
        def cli(cmd):
            self.log.append(cmd)
            if cmd=='core show channels count':return '0 active channels\n'
            if cmd=='dialplan show 708@hotel-lab':
                if not self.table:return 'There is no existence of 708@hotel-lab extension'
                lines=["[ Context 'hotel-lab' created by 'pbx_config' ]"]
                for i,(p,value) in enumerate(sorted(self.table.items())):
                    lines.append(("  '708' =>" if i==0 else " "*10)+f"    {p}. {value}    [pbx_config]")
                return "\n".join(lines)+f"\n-= 1 extension ({len(self.table)} priorities) in 1 context. =-\n"
            if cmd.startswith('dialplan add extension 708,') and cmd.endswith(' into hotel-lab'):
                num,data=cmd.split(',',1)[1].split(' into ',1)[0].split(',',1)
                if self.broken and int(num)==3:raise IOError("interrupted")
                if int(num) in self.table: raise RuntimeError("no overwrite")
                self.table[int(num)]=data
                return "Added"
            if cmd.startswith('dialplan remove extension 708@hotel-lab '):
                del self.table[int(cmd.split()[-1])]
                return 'Removed'
            raise ValueError(f'Unexpected command {cmd!r}')
        self.cli=cli
        obj=patch.object(bridge,'asterisk',side_effect=cli)
        obj.start()
        self.addCleanup(obj.stop)
    def test_existing_route_survives(self):
        self.table[1]='Dial(PJSIP/200,8)'
        with self.assertRaises(RuntimeError):
            with self.b.activated(self.root): self.fail("overwrote a route")
        self.assertEqual(self.table,{1:'Dial(PJSIP/200,8)'})
    def test_only_708_and_no_reload(self):
        with self.b.activated(self.root):
            self.assertIn(1,self.table)
            self.assertIn('19078',''.join(self.table.values()))
        self.assertEqual(self.table,{})
        self.assertTrue(all('706' not in x.split(',')[0] for x in self.log))
    def test_partial_install_rollback(self):
        self.broken=True
        with self.assertRaises(IOError):
            with self.b.activated(self.root):self.fail("never ready")
        self.assertEqual(self.table,{})
    def test_other_edit_prevents_cleanup(self):
        with self.assertRaises(RuntimeError):
            with self.b.activated(self.root):
                self.table[2]='ThirdParty()'
        self.assertEqual(self.table[2],'ThirdParty()')
    def test_parser_rejects_unexpected_and_file_owned(self):
        with self.assertRaises(RuntimeError):
            self.b.parse_route("local shell failure")
        with self.assertRaises(RuntimeError):
            self.b.parse_route("[ Context 'hotel-lab' created by 'pbx_config' ]\n '708' => 1. Answer() [extensions.conf:23]")
    def test_independent_if_prior_release_reloads_and_removes_our_route(self):
        with self.b.activated(self.root):
            self.table.clear()
        self.assertEqual(self.table,{})
