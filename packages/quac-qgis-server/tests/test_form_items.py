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


_ALL = ('Link', 'Unlink', 'SaveChildEdits', 'AddChildFeature', 'DuplicateChildFeature', 'DeleteChildFeature', 'ZoomToChildFeature')


def _relation(attributes: str, config: str = '') -> str:
    saved = f'<editor_configuration type="Map">{config}</editor_configuration>' if config else ''
    return f'<attributeEditorField name="asset_id"/><attributeEditorRelation name="r" showLabel="1" {attributes}>{saved}</attributeEditorRelation>'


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
            {'type': 'relation', 'after': 'asset_id', 'relation': 'r1', 'buttons': list(_ALL)},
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


class RelationEditors(unittest.TestCase):
    """The relation editor cases `formLayout.test.ts` checks, before the catalogue keeps the relations it carries."""

    def _item(self, tree: str) -> dict:
        layout = parse_form_layout(fromstring(_layer(tree)))  # nosec B314
        assert layout is not None
        return _form_item_to_json(layout.items[0])

    def test_buttons_as_qgis_reads_its_flags(self) -> None:
        def buttons(value: str) -> list:
            return self._item(_relation('relation="r1"', f'<Option type="QString" value="{value}" name="buttons"/>'))['buttons']
        self.assertEqual(buttons(''), list(_ALL))
        self.assertEqual(buttons('0'), [])
        self.assertEqual(buttons('AllButtons'), list(_ALL))
        self.assertEqual(buttons('ZoomToChildFeature|Link'), ['Link', 'ZoomToChildFeature'])
        self.assertEqual(buttons('Link|Bogus'), list(_ALL))
        self.assertEqual(buttons('6'), ['Link', 'Unlink'])
        self.assertEqual(buttons('1'), list(_ALL))

    def test_buttons_qgis_317_and_older_saved(self) -> None:
        self.assertEqual(self._item(_relation('relation="r1" buttons="Link|Unlink"'))['buttons'], ['Link', 'Unlink'])
        self.assertEqual(self._item(_relation('relation="r1" showUnlinkButton="1" showLinkButton="0"'))['buttons'], list(_ALL[1:]))
        self.assertEqual(self._item(_relation('relation="r1" showSaveChildEditsButton="no"'))['buttons'], [button for button in _ALL if button != 'SaveChildEdits'])

    def test_settings(self) -> None:
        config = '<Option type="bool" value="true" name="allow_add_child_feature_with_no_geometry"/><Option type="QString" value="AddChildFeature" name="buttons"/><Option type="bool" value="false" name="show_first_feature"/>'
        self.assertEqual(self._item(_relation('relation="r1" nmRelationId="r2" label="Visits" relationWidgetTypeId="custom_list"', config)), {
            'type': 'relation', 'after': 'asset_id', 'label': 'Visits', 'relation': 'r1', 'buttons': ['AddChildFeature'],
            'many_to_many': 'r2', 'show_first_feature': False, 'allow_add_without_geometry': True, 'widget': 'custom_list',
        })

    def test_form_on_add_and_link_filter(self) -> None:
        def item(attributes: str, value: str) -> dict:
            return self._item(_relation(f'relation="r1" {attributes}', f'<Option type="QString" value="{value}" name="filter_expression"/>'))
        self.assertEqual({key: value for key, value in item('forceSuppressFormPopup="1"', '&quot;done&quot; = 0 ').items() if key in ('form_on_add', 'link_filter')}, {'form_on_add': 'hide', 'link_filter': '"done" = 0 '})
        self.assertEqual(item('forceSuppressFormPopup="2"', '').get('form_on_add'), 'hide')
        for attributes, value in (('forceSuppressFormPopup="0"', '  '), ('forceSuppressFormPopup="yes"', ''), ('', '')):
            self.assertNotIn('form_on_add', item(attributes, value))
            self.assertNotIn('link_filter', item(attributes, value))

    def test_blank_or_none_relation_and_blank_action_are_skipped(self) -> None:
        layout = parse_form_layout(fromstring(_layer(  # nosec B314
            _relation('relation=""') + _relation('relation="[None]"') + '<attributeEditorAction name="" ActionUUID=" "/>'
        )))
        assert layout is not None
        self.assertEqual(layout.items, [])


if __name__ == '__main__':
    unittest.main()


class ServedFormItems(unittest.TestCase):
    """
    The plugin serves only the declared fields, which `quac:form_items` is not
    among, so the served catalogue carries no form item, and no `link_filter`
    naming a field QGIS Server hides, which `withoutHiddenFields` leaves out in
    the JavaScript's served catalogue.
    """

    def test_the_served_catalogue_carries_no_form_items(self) -> None:
        from pathlib import Path

        from quac_server import generate_server_stac_catalogue, parse_qgs_xml

        xml = (Path(__file__).resolve().parents[2] / 'quac' / 'spec' / 'examples' / 'form-relation-editor' / 'project.qgs').read_text(encoding='utf-8')
        hidden = xml.replace('<field configurationFlags="NoFlag" name="inspected_on"/>', '<field configurationFlags="HideFromWms" name="inspected_on"/>')
        for text in (xml, hidden):
            catalogue = generate_server_stac_catalogue(parse_qgs_xml(text), 'https://qgis.example.com/ows')
            collections = [*catalogue.get('collections', []), *(c for child in catalogue.get('catalogs', []) for c in child.get('collections', []))]
            self.assertTrue(collections)
            self.assertFalse(any('quac:form_items' in collection for collection in collections))
