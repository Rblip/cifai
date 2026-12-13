"""D-178, D-180: chart_pdf module for drawing charts in the PDF.

This module provides functions to convert chart blocks into reportlab Drawings
for the PDF. Colours come from chart_html.style_tokens().
"""
from reportlab.lib import colors
from reportlab.lib.units import cm
from reportlab.graphics.shapes import Drawing, Line, Rect, String

from chart_html import style_tokens


def _hex_to_color(hex_color):
    """Convert a hex color string to reportlab color."""
    if not hex_color or hex_color == 'None':
        return None
    hex_color = hex_color.lstrip('#')
    if len(hex_color) == 3:
        hex_color = ''.join([c * 2 for c in hex_color])
    try:
        r, g, b = int(hex_color[0:2], 16) / 255.0, int(hex_color[2:4], 16) / 255.0, int(hex_color[4:6], 16) / 255.0
        return colors.Color(r, g, b)
    except (ValueError, IndexError):
        return None


def _get_colors():
    """Get color values from the CSS."""
    tokens = style_tokens()
    return {
        'track': _hex_to_color(tokens.get('--fl-track')),
        'shade': _hex_to_color(tokens.get('--fl-shade')),
        'ink': _hex_to_color(tokens.get('--fl-ink')),
    }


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


def _wrap_text(text, max_width, font_name, font_size):
    """Wrap text to fit within max_width, returning a list of strings."""
    from reportlab.pdfbase.pdfmetrics import stringWidth
    words = text.split()
    if not words:
        return []
    lines = []
    current_line = [words[0]]
    for word in words[1:]:
        test_line = ' '.join(current_line + [word])
        if stringWidth(test_line, font_name, font_size) <= max_width:
            current_line.append(word)
        else:
            lines.append(' '.join(current_line))
            current_line = [word]
    if current_line:
        lines.append(' '.join(current_line))
    return lines


def _loans_flowable(chart):
    """Draw a break-even loans chart.
    
    Layout:
    - Column layout: label, track, result
    - Each row has a track Rect filled with --fl-track, from 0% to 100%
    - Shading Rect from break_even to 100%, filled with --fl-shade
    - Stake line at group's stake position
    - Text does not overlap tracks
    - Axis under the rows
    """
    rows = chart.get('rows', [])
    if not rows:
        return None
    
    colors_dict = _get_colors()
    track_color = colors_dict['track'] or colors.grey
    shade_color = colors_dict['shade'] or colors.lightgrey
    ink_color = colors_dict['ink'] or colors.black
    
    # Dimensions
    margin = 0.5 * cm
    width = 18 * cm
    label_width = 7 * cm
    result_width = 5 * cm
    track_width = width - label_width - result_width - 0.4 * cm
    row_height = 0.8 * cm
    row_spacing = 0.3 * cm
    track_x = margin + label_width
    result_x = track_x + track_width + 0.2 * cm
    
    # Total height: margin + rows + extra for sublabels + axis + label
    total_height = margin + len(rows) * (row_height + row_spacing) + 1.5 * cm
    d = Drawing(width, total_height)
    
    # Calculate y positions for each row
    row_ys = []
    y = total_height - margin
    for i in range(len(rows)):
        row_ys.append(y)
        y -= row_height + row_spacing
    
    # Draw tracks first (they're the background)
    for i, row in enumerate(rows):
        track = Rect(track_x, row_ys[i] - row_height, track_width, row_height,
                     fillColor=track_color, strokeColor=None)
        d.add(track)
    
    # Draw shadings
    for i, row in enumerate(rows):
        be = row.get('break_even')
        if be is not None and isinstance(be, (int, float)) and be < 1:
            shade_x = track_x + be * track_width
            shade = Rect(shade_x, row_ys[i] - row_height, track_width - (shade_x - track_x), row_height,
                         fillColor=shade_color, strokeColor=None)
            d.add(shade)
        elif be is not None and isinstance(be, dict):
            be_low = be.get('low', 0)
            be_high = be.get('high', 0)
            shade_x = track_x + be_low * track_width
            shade_width = (be_high - be_low) * track_width
            shade = Rect(shade_x, row_ys[i] - row_height, shade_width, row_height,
                         fillColor=shade_color, strokeColor=None)
            d.add(shade)
    
    # Draw stake lines
    for i, row in enumerate(rows):
        stake = row.get('stake', 0)
        stake_x = track_x + stake * track_width
        d.add(Line(stake_x, row_ys[i] - row_height, stake_x, row_ys[i],
                   strokeColor=ink_color, strokeWidth=1.5))
    
    # Draw labels (left of track)
    for i, row in enumerate(rows):
        label = row.get('label', '')
        label_x = margin
        label_y = row_ys[i] - row_height / 2
        d.add(String(label_x, label_y, label,
                      fontName='Helvetica', fontSize=10, fillColor=ink_color, textAnchor='start'))
    
    # Draw sublabels (left of track, below label) - wrapped to fit
    for i, row in enumerate(rows):
        sublabel = row.get('sublabel', '')
        if sublabel:
            sublabel_lines = _wrap_text(sublabel, label_width, 'Helvetica', 8)
            for line_idx, line in enumerate(sublabel_lines):
                sublabel_y = row_ys[i] - row_height - 0.3 * cm - line_idx * 0.35 * cm
                d.add(String(margin, sublabel_y, line,
                              fontName='Helvetica', fontSize=8, fillColor=ink_color, textAnchor='start'))
    
    # Draw results (right of track)
    for i, row in enumerate(rows):
        result = row.get('result', '')
        result_y = row_ys[i] - row_height / 2
        d.add(String(result_x, result_y, result,
                      fontName='Helvetica', fontSize=10, fillColor=ink_color, textAnchor='start'))
    
    # Draw axis under the last row
    last_row_y = row_ys[-1]
    axis_y = last_row_y - row_height - 0.5 * cm
    d.add(Line(track_x, axis_y, track_x + track_width, axis_y,
               strokeColor=ink_color, strokeWidth=1))
    
    # Axis ticks
    for tick_val in [0, 25, 50, 75, 100]:
        tick_x = track_x + (tick_val / 100) * track_width
        d.add(Line(tick_x, axis_y - 0.1 * cm, tick_x, axis_y + 0.1 * cm,
                   strokeColor=ink_color, strokeWidth=1))
        d.add(String(tick_x, axis_y - 0.4 * cm, f'{tick_val}%',
                      fontName='Helvetica', fontSize=8, fillColor=ink_color, textAnchor='middle'))
    
    # Axis label
    d.add(String(track_x + track_width / 2, axis_y - 1 * cm,
                 "group's stake in the borrower",
                 fontName='Helvetica', fontSize=10, fillColor=ink_color, textAnchor='middle'))
    
    return d


def _ladder_flowable(chart):
    """Draw a break-even ladder chart.
    
    Layout:
    - Panel with country name and saving
    - Companies with names and stakes above the rows
    - Each row has a track Rect filled with --fl-track, from 0% to 100%
    - Shading Rect from break_even to 100%, filled with --fl-shade
    - One line per company through all rows (not ticks)
    - Company names above the first row, centered on their line
    - Text does not overlap tracks
    - Axis under the rows
    """
    panels = chart.get('panels', [])
    if not panels:
        return None
    
    colors_dict = _get_colors()
    track_color = colors_dict['track'] or colors.grey
    shade_color = colors_dict['shade'] or colors.lightgrey
    ink_color = colors_dict['ink'] or colors.black
    
    # For now, handle one panel (Spain)
    panel = panels[0]
    country = panel.get('country', '')
    saving = panel.get('saving', '')
    companies = panel.get('companies', [])
    rows = panel.get('rows', [])
    
    # Dimensions
    margin = 0.5 * cm
    width = 18 * cm
    label_width = 4 * cm  # Smaller label column for ladder
    result_width = 5 * cm
    track_width = width - label_width - result_width - 2 * margin
    row_height = 0.8 * cm
    row_spacing = 0.3 * cm
    track_x = margin + label_width
    result_x = track_x + track_width + 0.2 * cm
    
    # Total height
    total_height = margin + 1.0 * cm + len(rows) * (row_height + row_spacing) + 1.5 * cm
    d = Drawing(width, total_height)
    
    # Calculate y positions
    header_y = total_height - margin
    companies_y = header_y - 0.6 * cm
    first_row_y = companies_y - 0.4 * cm
    row_ys = []
    y = first_row_y
    for i in range(len(rows)):
        row_ys.append(y)
        y -= row_height + row_spacing
    last_row_y = row_ys[-1]
    
    # Draw panel header
    d.add(String(margin, header_y, country,
                 fontName='Helvetica-Bold', fontSize=12, fillColor=ink_color, textAnchor='start'))
    d.add(String(margin + 3 * cm, header_y, saving,
                 fontName='Helvetica', fontSize=10, fillColor=ink_color, textAnchor='start'))
    
    # Draw company names above the rows
    for co in companies:
        x = track_x + co['stake'] * track_width
        d.add(String(x, companies_y, f"{co['name']} {int(co['stake']*100)}%",
                      fontName='Helvetica', fontSize=9, fillColor=ink_color, textAnchor='middle'))
    
    # Draw company lines through all rows
    for co in companies:
        x = track_x + co['stake'] * track_width
        # Lines should span from the top of the top track to the bottom of the bottom track
        line_top = first_row_y
        line_bottom = last_row_y - row_height
        d.add(Line(x, line_top, x, line_bottom,
                   strokeColor=ink_color, strokeWidth=1))
    
    # Draw tracks
    for i, row in enumerate(rows):
        track = Rect(track_x, row_ys[i] - row_height, track_width, row_height,
                     fillColor=track_color, strokeColor=None)
        d.add(track)
    
    # Draw shadings
    for i, row in enumerate(rows):
        be = row.get('break_even', 0)
        if be is not None and be < 1:
            shade_x = track_x + be * track_width
            shade = Rect(shade_x, row_ys[i] - row_height, track_width - (shade_x - track_x), row_height,
                         fillColor=shade_color, strokeColor=None)
            d.add(shade)
    
    # Draw labels (left of track) - wrapped to fit
    for i, row in enumerate(rows):
        label = row.get('label', '')
        label_lines = _wrap_text(label, label_width, 'Helvetica', 10)
        for line_idx, line in enumerate(label_lines):
            label_y = row_ys[i] - row_height / 2 + (len(label_lines) - 1 - 2 * line_idx) * 0.2 * cm
            d.add(String(margin, label_y, line,
                          fontName='Helvetica', fontSize=10, fillColor=ink_color, textAnchor='start'))
    
    # Draw results (right of track)
    for i, row in enumerate(rows):
        result = row.get('result', '')
        result_y = row_ys[i] - row_height / 2
        d.add(String(result_x, result_y, result,
                      fontName='Helvetica', fontSize=10, fillColor=ink_color, textAnchor='start'))
    
    # Draw axis under the last row
    axis_y = last_row_y - row_height - 0.5 * cm
    d.add(Line(track_x, axis_y, track_x + track_width, axis_y,
               strokeColor=ink_color, strokeWidth=1))
    
    # Axis ticks
    for tick_val in [0, 25, 50, 75, 100]:
        tick_x = track_x + (tick_val / 100) * track_width
        d.add(Line(tick_x, axis_y - 0.1 * cm, tick_x, axis_y + 0.1 * cm,
                   strokeColor=ink_color, strokeWidth=1))
        d.add(String(tick_x, axis_y - 0.4 * cm, f'{tick_val}%',
                      fontName='Helvetica', fontSize=8, fillColor=ink_color, textAnchor='middle'))
    
    # Axis label
    d.add(String(track_x + track_width / 2, axis_y - 1 * cm,
                 "group's stake in the borrower",
                 fontName='Helvetica', fontSize=10, fillColor=ink_color, textAnchor='middle'))
    
    return d
