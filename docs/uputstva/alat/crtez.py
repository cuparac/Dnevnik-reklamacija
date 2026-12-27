"""Crtež oštećene gume – primer priloga na slikama za uputstva i README (nije fotografija kupca)."""

from __future__ import annotations

import io
import math

import wx


def tire(w: int = 1500, h: int = 1100, damaged: bool = True) -> bytes:
    """JPEG; ``damaged`` – izbočina na boku, zaokružena."""
    bmp = wx.Bitmap(w, h)
    dc = wx.MemoryDC(bmp)
    g = wx.GraphicsContext.Create(dc)
    c = wx.Colour
    g.SetPen(wx.NullPen)
    g.SetBrush(g.CreateLinearGradientBrush(0, 0, 0, h, c(222, 226, 232), c(176, 184, 196)))
    g.DrawRectangle(0, 0, w, h)
    g.SetBrush(g.CreateLinearGradientBrush(0, h * .8, 0, h, c(150, 158, 170), c(120, 128, 140)))
    g.DrawRectangle(0, h * .8, w, h * .2)
    cx, cy, R = w * .47, h * .5, h * .42

    def circle(x: float, y: float, rx: float, ry: float) -> None:
        g.DrawEllipse(x - rx, y - ry, 2 * rx, 2 * ry)

    g.SetBrush(wx.Brush(c(0, 0, 0, 45)))
    circle(cx, cy + R * .98, R * .95, R * .12)
    g.SetBrush(g.CreateRadialGradientBrush(cx - R * .2, cy - R * .3, cx, cy, R, c(78, 80, 84), c(30, 31, 34)))
    circle(cx, cy, R, R)
    if damaged:
        x, y = cx + R * .8, cy - R * .36
        g.SetBrush(g.CreateRadialGradientBrush(x - 12, y - 12, x, y, R * .2, c(112, 114, 120), c(40, 41, 45)))
        circle(x, y, R * .17, R * .2)
    g.SetPen(wx.Pen(c(20, 20, 22), 9))
    for i in range(72):  # šara
        a = i * math.pi / 36
        g.StrokeLine(cx + R * .93 * math.cos(a), cy + R * .93 * math.sin(a), cx + R * math.cos(a + .03), cy + R * math.sin(a + .03))
    g.SetBrush(wx.TRANSPARENT_BRUSH)
    g.SetPen(wx.Pen(c(96, 98, 104), 4))
    circle(cx, cy, R * .72, R * .72)
    r = R * .6  # felna
    g.SetPen(wx.Pen(c(120, 126, 136), 6))
    g.SetBrush(g.CreateLinearGradientBrush(cx - r, cy - r, cx + r, cy + r, c(226, 230, 236), c(140, 147, 158)))
    circle(cx, cy, r, r)
    g.SetPen(wx.NullPen)
    g.SetBrush(wx.Brush(c(52, 56, 64)))
    for i in range(5):
        a = i * 2 * math.pi / 5 - math.pi / 2
        path = g.CreatePath()
        for n, (k, t) in enumerate(((.28, a - .32), (.88, a - .42), (.88, a + .42), (.28, a + .32))):
            point = cx + r * k * math.cos(t), cy + r * k * math.sin(t)
            if n:
                path.AddLineToPoint(*point)
            else:
                path.MoveToPoint(*point)
        path.CloseSubpath()
        g.FillPath(path)
    g.SetBrush(wx.Brush(c(100, 107, 118)))
    circle(cx, cy, r * .17, r * .17)
    if damaged:
        g.SetBrush(wx.TRANSPARENT_BRUSH)
        g.SetPen(wx.Pen(c(214, 40, 50), 12))
        circle(cx + R * .82, cy - R * .35, R * .3, R * .33)
    del g
    dc.SelectObject(wx.NullBitmap)
    img = bmp.ConvertToImage()
    img.SetOption(wx.IMAGE_OPTION_QUALITY, 88)
    out = io.BytesIO()
    img.SaveFile(out, wx.BITMAP_TYPE_JPEG)
    return out.getvalue()
