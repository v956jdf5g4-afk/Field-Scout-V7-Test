import tempfile,unittest
from pathlib import Path
from start_trial import arguments
class Setup(unittest.TestCase):
    def test_loopback(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'new';a=arguments(p,8766);self.assertIn(str(p/'registry.sqlite3'),a);self.assertFalse(p.exists());self.assertNotIn('--private-lan-ip',a)
    def test_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'new'
            for ip,cert,key in [('0.0.0.0',None,None),('192.168.1.2',None,None),('8.8.8.8',None,None),(None,'x','y')]:
                with self.assertRaises(ValueError):arguments(p,8766,ip,cert,key)
            self.assertFalse(p.exists())
    def test_private_args(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);c=p/'cert';k=p/'key';c.touch();k.touch();a=arguments(p/'new',8766,'192.168.1.2',c,k);self.assertIn('--tls-cert',a);self.assertIn('192.168.1.2',a)
if __name__=='__main__':unittest.main()
