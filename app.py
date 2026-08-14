"""
Dash application instance.
All layout and callback modules import `app` from here.
"""
from __future__ import annotations

import dash
import dash_bootstrap_components as dbc

app = dash.Dash(
    __name__,
    external_stylesheets=[dbc.themes.DARKLY],
    suppress_callback_exceptions=True,
    compress=True,
)
app.title = "HPC Cluster Management Console"

# Enable gzip/brotli compression for all HTTP responses.
# Dash JS bundles (~21 MB uncompressed) compress to ~3 MB, dramatically
# reducing initial page load time.
try:
    from flask_compress import Compress
    Compress(app.server)
except ImportError:
    pass  # flask-compress not installed — serve uncompressed

app.index_string = '''<!DOCTYPE html>
<html>
    <head>
        {%metas%}
        <title>{%title%}</title>
        {%favicon%}
        {%css%}
    </head>
    <body>
        {%app_entry%}
        <footer>
            {%config%}
            {%scripts%}
            {%renderer%}
        </footer>
    </body>
</html>'''
