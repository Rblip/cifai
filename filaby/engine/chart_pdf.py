"""D-178: chart_pdf module for drawing charts in the PDF.

This module provides functions to convert chart blocks into reportlab Drawings
for the PDF. Colours come from chart_html.style_tokens().
"""
from reportlab.lib import colors
from reportlab.lib.units import cm
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String

from chart_html import style_tokens


def _hex_to_color(hex_color):
    """Convert a hex color string to reportlab color."""
    if not hex_color:
        return colors.black
    hex_color = hex_color.lstrip('#')
    if len(hex_color) == 3:
        hex_color = ''.join([c * 2 for c in hex_color])
    r, g, b = int(hex_color[0:2], 16) / 255.0, int(hex_color[2:4], 16) / 255.0, int(hex_color[4:6], 16) / 255.0
    return colors.Color(r, g, b)


def _get_tokens():
    """Get style tokens from the CSS."""
    tokens = style_tokens()
    return tokens


def chart_flowable(block):
    """Return a reportlab Drawing for a chart block.
    
    Draws from block["chart"]: row labels, results, axis ticks and label,
    shaded parts, stake lines. For ladder: also country name, saving line,
    and company names.
    
    Colours from chart_html.style_tokens().
    """
    chart = block.get('chart', {})
    kind = chart.get('kind')
    
    if kind == 'break_even_loans':
        return _loans_flowable(chart)
    elif kind == 'break_even_ladder':
        return _ladder_flowable(chart)
    else:
        return None


def _loans_flowable(chart):
    """Draw a break-even loans chart."""
    rows = chart.get('rows', [])
    if not rows:
        return None
    
    tokens = _get_tokens()
    
    # Get colors
    ink_color = _hex_to_color(tokens.get('--fl-ink', '#000000'))
    shade_color = _hex_to_color(tokens.get('--fl-shade', '#cccccc'))
    
    # Calculate dimensions
    width = 18 * cm
    margin = 1 * cm
    track_height = 0.6 * cm
    row_spacing = 0.5 * cm
    label_width = 8 * cm
    
    # Start with a reasonable height
    total_rows = len(rows)
    height = margin * 2 + total_rows * (track_height + row_spacing) + 3 * cm
    d = Drawing(width, height)
    
    # Draw rows
    y = height - margin - track_height
    for row in rows:
        label = row.get('label', '')
        sublabel = row.get('sublabel', '')
        be = row.get('break_even')
        stake = row.get('stake', 0)
        result = row.get('result', '')
        
        # Draw label
        d.add(String(margin, y + track_height / 2, label, fontName='Helvetica', fontSize=10, fillColor=ink_color))
        
        # Draw sublabel
        if sublabel:
            d.add(String(margin, y - track_height / 2, sublabel, fontName='Helvetica', fontSize=8, fillColor=ink_color))
        
        # Draw track (background)
        track_y = y
        d.add(Line(margin, track_y, width - margin, track_y, strokeColor=colors.grey, strokeWidth=0.5))
        d.add(Line(margin, track_y + track_height, width - margin, track_y + track_height, strokeColor=colors.grey, strokeWidth=0.5))
        
        # Draw shade
        if be is not None and isinstance(be, (int, float)) and be < 1:
            x = margin + be * (width - 2 * margin)
            d.add(Rect(x, track_y, width - 2 * margin - x, track_height, 
                       fillColor=shade_color, strokeColor=None))
        elif be is not None and isinstance(be, dict):
            # Range: {low, high}
            be_low = be.get('low', 0)
            be_high = be.get('high', 0)
            x1 = margin + be_low * (width - 2 * margin)
            x2 = margin + be_high * (width - 2 * margin)
            d.add(Rect(x1, track_y, x2 - x1, track_height, 
                       fillColor=shade_color, strokeColor=None))
        
        # Draw stake line
        x_stake = margin + stake * (width - 2 * margin)
        d.add(Line(x_stake, track_y, x_stake, track_y + track_height, strokeColor=ink_color, strokeWidth=2))
        
        # Draw result
        d.add(String(width - margin - 5 * cm, y + track_height / 2, result, 
                     fontName='Helvetica', fontSize=10, fillColor=ink_color, textAnchor='end'))
        
        y -= track_height + row_spacing
    
    # Draw axis
    axis_y = y - 1 * cm
    d.add(Line(margin, axis_y, width - margin, axis_y, strokeColor=ink_color, strokeWidth=1))
    for tick in [0, 25, 50, 75, 100]:
        x = margin + tick / 100 * (width - 2 * margin)
        d.add(Line(x, axis_y - 0.2 * cm, x, axis_y + 0.2 * cm, strokeColor=ink_color, strokeWidth=1))
        d.add(String(x, axis_y - 0.5 * cm, f'{tick}%', fontName='Helvetica', fontSize=8, fillColor=ink_color, textAnchor='middle'))
    
    # Axis label
    d.add(String(width / 2, axis_y - 1 * cm, "group's stake in the borrower", 
                 fontName='Helvetica', fontSize=10, fillColor=ink_color, textAnchor='middle'))
    
    return d


def _ladder_flowable(chart):
    """Draw a break-even ladder chart."""
    panels = chart.get('panels', [])
    if not panels:
        return None
    
    tokens = _get_tokens()
    
    # Get colors
    ink_color = _hex_to_color(tokens.get('--fl-ink', '#000000'))
    shade_color = _hex_to_color(tokens.get('--fl-shade', '#cccccc'))
    
    # Calculate dimensions
    width = 18 * cm
    margin = 1 * cm
    row_height = 0.8 * cm
    
    # For now, just draw the first panel
    panel = panels[0]
    country = panel.get('country', '')
    saving = panel.get('saving', '')
    companies = panel.get('companies', [])
    rows = panel.get('rows', [])
    
    total_rows = len(rows)
    height = margin * 2 + total_rows * row_height + 5 * cm
    d = Drawing(width, height)
    
    # Draw panel header
    d.add(String(margin, height - margin, country, 
                 fontName='Helvetica-Bold', fontSize=12, fillColor=ink_color))
    d.add(String(margin + 3 * cm, height - margin, saving, 
                 fontName='Helvetica', fontSize=10, fillColor=ink_color))
    
    # Draw companies
    y = height - margin - 1.5 * cm
    for c in companies:
        d.add(String(margin, y, f'{c["name"]} {int(c["stake"]*100)}%', 
                     fontName='Helvetica', fontSize=10, fillColor=ink_color))
        y -= 0.5 * cm
    
    # Draw rows
    y = height - margin - 3 * cm
    for row in rows:
        label = row.get('label', '')
        be = row.get('break_even', 0)
        result = row.get('result', '')
        
        # Draw label
        d.add(String(margin, y, label, fontName='Helvetica', fontSize=10, fillColor=ink_color))
        
        # Draw track line
        track_y = y - 0.3 * cm
        d.add(Line(margin, track_y, width - margin, track_y, strokeColor=colors.grey, strokeWidth=0.5))
        
        # Draw shade
        if be is not None and be < 1:
            x = margin + be * (width - 2 * margin)
            d.add(Rect(x, track_y - 0.1 * cm, width - 2 * margin - x, 0.2 * cm, 
                       fillColor=shade_color, strokeColor=None))
        
        # Draw company lines
        for c in companies:
            x_stake = margin + c["stake"] * (width - 2 * margin)
            d.add(Line(x_stake, track_y - 0.15 * cm, x_stake, track_y + 0.05 * cm, 
                       strokeColor=ink_color, strokeWidth=1))
        
        # Draw result
        d.add(String(width - margin - 3 * cm, y, result, fontName='Helvetica', fontSize=10, fillColor=ink_color, textAnchor='end'))
        
        y -= row_height
    
    # Draw axis
    axis_y = y - 1 * cm
    d.add(Line(margin, axis_y, width - margin, axis_y, strokeColor=ink_color, strokeWidth=1))
    for tick in [0, 25, 50, 75, 100]:
        x = margin + tick / 100 * (width - 2 * margin)
        d.add(Line(x, axis_y - 0.2 * cm, x, axis_y + 0.2 * cm, strokeColor=ink_color, strokeWidth=1))
        d.add(String(x, axis_y - 0.5 * cm, f'{tick}%', fontName='Helvetica', fontSize=8, fillColor=ink_color, textAnchor='middle'))
    
    # Axis label
    d.add(String(width / 2, axis_y - 1 * cm, "group's stake in the borrower", 
                 fontName='Helvetica', fontSize=10, fillColor=ink_color, textAnchor='middle'))
    
    return d
