"""D-178: chart_html module for turning chart blocks into HTML fragments.

This module provides functions to convert chart data blocks into HTML fragments
with fixed class names. The stylesheet (filaby-charts.css) controls the visual
appearance through CSS variables.
"""


def style_tokens():
    """Return the CSS custom property values from the stylesheet's :root block.
    
    The PDF uses these values for consistent styling.
    Returns a dict with keys: 'fl-shade', 'fl-ink', 'fl-hatch', etc.
    """
    import re
    from pathlib import Path
    
    css_file = Path(__file__).parent.parent / "assets" / "filaby-charts.css"
    
    if not css_file.exists():
        return {}
    
    css_content = css_file.read_text(encoding="utf-8")
    
    # Extract :root block
    root_match = re.search(r':root\s*\{([^}]*)\}', css_content, re.DOTALL)
    if not root_match:
        return {}
    
    root_block = root_match.group(1)
    
    # Extract all --fl-* variables
    tokens = {}
    for match in re.finditer(r'--fl-([a-zA-Z0-9-]+)\s*:\s*([^;]+)', root_block):
        var_name = match.group(1)
        value = match.group(2).strip()
        tokens[f'--fl-{var_name}'] = value
    
    return tokens
