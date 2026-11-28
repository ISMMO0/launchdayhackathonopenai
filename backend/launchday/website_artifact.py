"""Portable source artifact. Generated code is never executed on the API server."""
import html
import io
import json
import re
import zipfile
from html.parser import HTMLParser
from typing import Annotated

from pydantic import Field

from .models import ModelOutput

Text = Annotated[str, Field(min_length=1, max_length=80000)]
CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
       "img-src data:; connect-src 'none'; font-src 'none'; frame-src 'none'; "
       "object-src 'none'; base-uri 'none'; form-action 'none'")


class WebsiteSource(ModelOutput):
    language: Annotated[str, Field(pattern=r"^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*$", max_length=35)]
    body_html: Text
    css: Text
    javascript: Annotated[str, Field(max_length=24000)]
    review: Annotated[str, Field(min_length=1, max_length=2000)]


class WebsiteArtifact(ModelOutput):
    format: str = 'standalone-html-v1'
    document: str
    design_brief: dict
    skills_sha256: str
    skills: dict[str, str]
    review: str


class Markup(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags = []
        self.ids = set()
        self.targets = []

    def handle_starttag(self, tag, attrs):
        if tag in {'script', 'style', 'base', 'iframe', 'object', 'embed', 'link', 'meta', 'html', 'head', 'body',
                   'foreignobject', 'animate', 'set'}:
            raise ValueError('Website contains an unsupported embedded resource or document wrapper.')
        self.tags.append(tag)
        for key, value in attrs:
            if key.startswith('on') or key in {'srcdoc', 'action', 'formaction', 'target', 'srcset', 'ping'}:
                raise ValueError('Website contains an unsupported action.')
            if key == 'id':
                if value in self.ids:
                    raise ValueError('Website contains duplicate IDs.')
                self.ids.add(value)
            if key in {'href', 'xlink:href'}:
                if not value or not value.startswith('#') or len(value) == 1:
                    raise ValueError('Website links must point to real sections in this document.')
                self.targets.append(value[1:])
            if key == 'src' and not (tag == 'img' and value and value.startswith('data:image/')):
                raise ValueError('Website assets must be embedded images.')

    handle_startendtag = handle_starttag


def document(source: WebsiteSource, name: str) -> str:
    parser = Markup()
    parser.feed(source.body_html)
    if parser.tags.count('h1') != 1 or 'main' not in parser.tags:
        raise ValueError('Website needs one H1 and a main landmark.')
    if any(target not in parser.ids for target in parser.targets):
        raise ValueError('Website contains a broken section link.')
    if re.search(r'</(?:script|style)', source.css + source.javascript, re.I):
        raise ValueError('Website source closes its embedding element.')
    if re.search(r'@import|url\s*\(', source.css, re.I):
        raise ValueError('Website CSS must be self-contained.')
    if re.search(r'\b(?:fetch|XMLHttpRequest|WebSocket|EventSource|eval|importScripts)\b|\bimport\s*\(', source.javascript):
        raise ValueError('Website scripts must work locally without network or dynamic code.')
    # srcdoc inherits the parent's base URL. Native fragment navigation would reload the host app
    # inside the frame; resolve validated fragments locally instead.
    navigation = """document.addEventListener('click', function(event) {
      const link = event.target.closest && event.target.closest('a[href^="#"]');
      if (link) { event.preventDefault(); const target = document.getElementById(link.getAttribute('href').slice(1));
        if (target) target.scrollIntoView({block:'start'}); }
    });"""
    return (f'<!doctype html><html lang="{source.language}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta http-equiv="Content-Security-Policy" content="{html.escape(CSP, quote=True)}">'
            f'<title>{html.escape(name)}</title><style>{source.css}</style></head><body>'
            f'{source.body_html}<script>{navigation}\n{source.javascript}</script></body></html>')


def archive(site: dict) -> bytes:
    artifact = site['artifact']
    files = {
        'index.html': artifact['document'],
        'DESIGN.md': '# Design brief\n\n```json\n' + json.dumps(artifact['design_brief'], ensure_ascii=False, indent=2) + '\n```\n',
        'REVIEW.md': '# Generator self-review (not a browser test)\n\n' + artifact['review'],
        'README.md': '# ' + site['name'] + '\n\nOpen index.html in your browser, or serve this folder with '
                     '`python3 -m http.server 8080`. No install or API keys are needed.\n\n'
                     'This is a standalone landing-page prototype, not a full SaaS application. '
                     'Interactions are local demonstrations; forms do not send or save submissions. '
                     'Review the generated code before deployment. Connect a real backend separately.\n\n'
                     'Design references are inspiration, not copied assets or verified visual audits.\n',
        **{'skills/' + name: body for name, body in artifact['skills'].items()},
    }
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as result:
        for name, content in files.items():
            result.writestr(name, content)
    return output.getvalue()
