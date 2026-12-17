"""Small labelled examples shared by source and browser regression tests.

Each row isolates one signal. Zero means silence for that signal only.
"""
CASES = (
    ('video_no_src', 'video_captions', 1, '<video controls><track kind="captions"></video>'),
    ('video_blank_src', 'video_captions', 1, '<video controls><track src="  "></video>'),
    ('video_empty_kind', 'video_captions', 1, '<video controls><track kind="" src="v.vtt"></video>'),
    ('audio_empty_kind', 'audio_no_transcript', 1, '<audio controls><track kind="" src="v.vtt"></audio>'),
    ('video_default_kind', 'video_captions', 0, '<video controls><track src="v.vtt" srclang="gl"></video>'),
    ('video_tracks', 'video_captions', 0,
     '<video controls><track kind="CAPTIONS" src="v.vtt"><track kind="captions"></video>'),
    ('padded_frame', 'iframe_title', 0, '<iframe tabindex="-01"></iframe>'),
    ('signed_tab', 'tabindex_pos', 1, '<button tabindex=" +2x">Go</button>'),
    ('unicode_space', 'tabindex_pos', 0, '<button tabindex="&nbsp;2">Go</button>'),
    ('focus_frame', 'iframe_title', 1, '<iframe role="presentation" tabindex="0"></iframe>'),
    ('global_frame', 'iframe_title', 1, '<iframe role="none" aria-live="polite"></iframe>'),
    ('named_frame', 'iframe_title', 0, '<iframe role="none" tabindex="0" title="Map"></iframe>'),
    ('empty_global', 'iframe_title', 0, '<iframe role="none" aria-label=" "></iframe>'),
    ('off_tab', 'iframe_title', 0, '<iframe tabindex="-1" aria-live="polite"></iframe>'),
    ('chapters', 'audio_no_transcript', 1,
     '<audio controls><track kind="chapters" src="c.vtt"></audio>'),
    ('metadata', 'audio_no_transcript', 1,
     '<audio controls><track kind="metadata" src="m.vtt"></audio>'),
    ('missing_src', 'audio_no_transcript', 1, '<audio controls><track kind="captions"></audio>'),
    ('missing_text', 'audio_no_transcript', 1,
     '<audio controls aria-describedby="gone empty"></audio><p id="empty"> </p>'),
    ('forward_text', 'audio_no_transcript', 0,
     '<audio controls aria-describedby="gone tr"></audio><p id="tr"><b>Transcript</b></p>'),
    ('default_kind', 'audio_no_transcript', 0, '<audio controls><track src="text.vtt"></audio>'),
    ('captioned', 'audio_no_transcript', 0,
     '<audio controls><track kind="CAPTIONS" src="c.vtt"></audio>'),
    ('shown', 'video_captions', 1, '<video style="display:none;display:block" controls></video>'),
    ('hidden_last', 'video_captions', 0, '<video style="display:block;display:none"></video>'),
    ('important_parent', 'video_captions', 0,
     '<div style="display: none !important; display:block"><video></video></div>'),
    ('visible_parent', 'video_captions', 1,
     '<div style="visibility:hidden!important; visibility:visible!important"><video></video></div>'),
    ('commented', 'video_captions', 0, '<video style="display: /* hidden */ none"></video>'),
    ('quoted', 'video_captions', 1, '''<video style="--label:'x;display:none;y'"></video>'''),
    ('custom_prop', 'video_captions', 1, '<video style="--display:none"></video>'),
)

SHAPE = '<svg width="50" height="50"><rect width="30" height="30"/></svg>'
RENDERED = (
    ('transparent_parent', 0, '<div style="opacity:0">' + SHAPE + '</div>'),
    ('nested_opacity', 0, '<div style="opacity:.2"><div style="opacity:.2">' + SHAPE + '</div></div>'),
    ('visible_shape', 1, '<div style="opacity:.5">' + SHAPE + '</div>'),
    ('hidden_group', 0, '<svg><g opacity="0"><rect width="30" height="30"/></g></svg>'),
)
