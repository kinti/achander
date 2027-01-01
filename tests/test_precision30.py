import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from bench.paired_panel import compatibility,level,target
from a11y_toolkit.a11yaudit import audit_html
from a11y_toolkit.a11ydom import _add


class Evidence(unittest.TestCase):
    def test_flags(self):
        for flag in ('requires_media_review','requires_review'):
            self.assertEqual(level([{'severity':'high',flag:True}]),'R')
        self.assertEqual(level([{'severity':'medium','requires_review':True},{'severity':'high'}]),'D')
        f=[]
        _add(f,'en','medium','1.2.2','video_captions',n=1)
        self.assertTrue(f[0]['requires_review'])
        self.assertEqual(level(f),'R')

    def test_svg(self):
        for html,signal in [('<svg role="img"></svg>','img_no_alt'),
                            ('<button><svg></svg></button>','ctrl_name'),
                            ('<a href="/"><svg></svg></a>','ctrl_name'),
                            ('<button aria-label="Close"><svg></svg></button>',None),
                            ('<svg role="presentation"></svg>',None),
                            ('<svg aria-hidden="true"></svg>',None),
                            ('<svg role="img"><title>Map</title></svg>',None)]:
            found={f['signal'] for f in audit_html(html)['findings']} & {'img_no_alt','ctrl_name'}
            self.assertEqual(found,{signal} if signal else set(),html)

    def test_profile(self):
        a=[dict(signal='scroll_region_native_focus',examples=['main > section (32px)'])]
        b=[dict(signal='scroll_region_unfocusable',examples=['main > section (18px)'])]
        self.assertEqual(compatibility(a,b),{'main > section'})
        self.assertFalse(compatibility(a,a))
        self.assertFalse(compatibility(a,[dict(b[0],examples=['aside'])]))

    def test_target(self):
        f=[dict(signal='aria_value_invalid',severity='medium',paths=['div'])]
        self.assertEqual(target('6cfa84',f,'div'),'different_rule')
        self.assertEqual(target('6a7281',f,'p'),'unverified_target')
        self.assertEqual(target('6a7281',f,'div'),'D')


if __name__=='__main__':
    unittest.main()
