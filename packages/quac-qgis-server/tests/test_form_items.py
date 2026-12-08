"""
`parse_form_layout` reads a form's text, HTML and spacer items and a field's
Show label as `parseFormLayout` does (`packages/quac/src/generate/formLayout.test.ts`),
in the cases no example covers: a `showLabel` that is not a number, a blank
name, and the white space QGIS writes around a `<labelStyle>`.
"""

from __future__ import annotations

import unittest
from xml.etree.ElementTree import fromstring  # nosec B405

from quac_server.generate.normalized_project import _form_item_to_json
from quac_server.parse.parse_form_layout import parse_form_layout

_LABEL_STYLE = (
    '<labelStyle labelColor="0,0,0,255,rgb:0,0,0,1" overrideLabelColor="0" overrideLabelFont="0">\n'
    '  <labelFont description="Sans Serif,9,-1,5,50,0,0,0,0,0" italic="0" bold="0" underline="0" strikethrough="0" style=""/>\n'
    '</labelStyle>'
)


def _layer(tree: str) -> str:
    return f'<maplayer><editorlayout>tablayout</editorlayout><attributeEditorForm>{tree}</attributeEditorForm></maplayer>'


def _text(name: str, show_label: str, text: str) -> str:
    return f'<attributeEditorTextElement name="{name}" showLabel="{show_label}">\n{_LABEL_STYLE}{text}</attributeEditorTextElement>'


class FormItems(unittest.TestCase):
    def test_items_follow_the_field_before_them_with_its_place(self) -> None:
        layout = parse_form_layout(fromstring(_layer(  # nosec B314
            _text('Intro', '0', 'Check it.')
            + '<attributeEditorField name="asset_id" showLabel="0"/>'
            + '<attributeEditorContainer name="Repair" type="GroupBox" collapsed="1" visibilityExpressionEnabled="1" visibilityExpression="&quot;condition&quot; = \'P\'">'
            + '<attributeEditorHtmlElement name="How" showLabel="1">&lt;p>Fix&lt;/p></attributeEditorHtmlElement>'
            + '<attributeEditorSpacerElement name="" showLabel="1" drawLine="1"/>'
            + '</attributeEditorContainer>'
            + '<attributeEditorRelation name="inspections" relation="r1" showLabel="1"/>'
        )))
        assert layout is not None
        self.assertFalse(layout.fields[0].show_label)
        self.assertEqual([_form_item_to_json(item) for item in layout.items], [
            {'type': 'text', 'text': 'Check it.'},
            {'type': 'html', 'after': 'asset_id', 'label': 'How', 'section': ['Repair'], 'section_collapsed': [True], 'visible_when': ['"condition" = \'P\''], 'html': '<p>Fix</p>'},
            {'type': 'spacer', 'after': 'asset_id', 'section': ['Repair'], 'section_collapsed': [True], 'visible_when': ['"condition" = \'P\''], 'line': True},
        ])

    def test_labels_and_text_as_qgis_reads_them(self) -> None:
        layout = parse_form_layout(fromstring(_layer(  # nosec B314
            '<attributeEditorField name="a" showLabel="no"/>'
            + '<attributeEditorField name="b"/>'
            + _text('Shown', '2', '  Two\n lines  ')
            + _text('Not a number', 'yes', 'c')
            + _text('  ', '1', 'd')
        )))
        assert layout is not None
        self.assertEqual([field.show_label for field in layout.fields], [False, True])
        self.assertEqual([(item.label, item.text) for item in layout.items], [('Shown', '  Two\n lines  '), (None, 'c'), (None, 'd')])


if __name__ == '__main__':
    unittest.main()
