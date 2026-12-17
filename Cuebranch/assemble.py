from pathlib import Path

root = Path(__file__).parent
html = (root/'template.html').read_text()
for script in ('music', 'import', 'canvas', 'print'):
    source = (root/(script+'.js')).read_text()
    assert '</script' not in source.lower()
    html = html.replace('/* '+script.upper()+'_JS */',source)
(root/'index.html').write_text(html)
