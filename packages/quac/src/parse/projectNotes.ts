import type { FieldRelationReference, FieldValueRelation, LayerEntry, PresetFilter, ProjectNote, ProjectNoteReason, QgsRelation } from '../model/QgsProject.ts'

/**
 * The rules that decide whether a setting naming another layer reaches the
 * catalogue, and the notes for those that do not. `generateStacCatalogue`
 * applies the same rules through these functions, so a note and the catalogue
 * cannot disagree.
 */

/**
 * The layer a Value Relation widget reads its choices from: the layer whose
 * id the widget names, and where none has it the first layer with the name it
 * names, as QGIS finds it (`QgsVectorLayerRef::resolveByIdOrNameOnly`,
 * `src/core/qgsvectorlayerref.cpp`, `qgis/QGIS@master`). Undefined where the
 * project holds neither.
 */
export function findValueRelationLookup(
  widget: FieldValueRelation,
  layers: readonly LayerEntry[],
  layersById: ReadonlyMap<string, LayerEntry>
): LayerEntry | undefined {
  return layersById.get(widget.layerId) ?? layers.find((candidate) => candidate.name === widget.layerName)
}

/**
 * The relation a Relation Reference widget offers the parent features of:
 * among the project's relations joining this field of this layer to a parent
 * the project holds, the one whose id the widget names, and otherwise the
 * first, as QGIS falls back to the first relation referencing the field
 * (`QgsRelationReferenceWidgetWrapper::initWidget`,
 * `src/gui/editorwidgets/qgsrelationreferencewidgetwrapper.cpp`,
 * `qgis/QGIS@release-3_40`). Undefined where no such relation exists.
 */
export function findRelationReferenceRelation(
  layerId: string,
  field: string,
  widget: FieldRelationReference,
  relations: readonly QgsRelation[],
  layersById: ReadonlyMap<string, LayerEntry>
): QgsRelation | undefined {
  const joining = relations.filter((relation) => (
    relation.childLayerId === layerId &&
    isRelationInProject(relation, layersById) &&
    relation.fieldPairs.some((pair) => pair.childField === field)
  ))
  return joining.find((relation) => relation.id === widget.relationId) ?? joining[0]
}

/** Whether the project holds both of a relation's layers. */
export function isRelationInProject(relation: QgsRelation, layersById: ReadonlyMap<string, LayerEntry>): boolean {
  return layersById.has(relation.parentLayerId) && layersById.has(relation.childLayerId)
}

/** Whether the project holds a filter's layer and that layer has its field. */
export function isFilterInProject(filter: PresetFilter, layersById: ReadonlyMap<string, LayerEntry>): boolean {
  return layersById.get(filter.layerId)?.fieldNames.includes(filter.field) ?? false
}

/**
 * The notes for the settings that name another layer and do not reach the
 * catalogue: Value Relations, Relation References, relations and filters, in
 * that order, and each in the project's order. A Relation Reference with no
 * relation is noted as a widget left out, as the catalogue records it. `textFilters` are the Mergin Maps `Text` filters
 * `parseMerginFilters` passes over.
 */
export function crossLayerNotes(
  layers: readonly LayerEntry[],
  relations: readonly QgsRelation[],
  filters: readonly PresetFilter[],
  textFilters: readonly PresetFilter[]
): ProjectNote[] {
  const layersById = new Map(layers.map((layer) => [layer.id, layer]))
  const noteFor = (layerId: string, field: string | null, reason: ProjectNoteReason, text: string | null): ProjectNote => (
    { layerId, layerName: layersById.get(layerId)?.name ?? '', field, reason, text }
  )

  const notes: ProjectNote[] = []
  for (const layer of layers) {
    for (const [field, widget] of Object.entries(layer.fieldValueRelations)) {
      if (!findValueRelationLookup(widget, layers, layersById)) notes.push(noteFor(layer.id, field, 'value-relation', widget.layerName || widget.layerId))
    }
  }
  for (const layer of layers) {
    for (const [field, widget] of Object.entries(layer.fieldRelationReferences ?? {})) {
      if (!findRelationReferenceRelation(layer.id, field, widget, relations, layersById)) notes.push(noteFor(layer.id, field, 'widget', 'RelationReference'))
    }
  }
  for (const relation of relations) {
    if (!isRelationInProject(relation, layersById)) notes.push(noteFor(relation.childLayerId, null, 'relation', relation.name || relation.id))
  }
  for (const filter of filters) {
    if (!isFilterInProject(filter, layersById)) notes.push(noteFor(filter.layerId, filter.field, 'filter', null))
  }
  for (const filter of textFilters) notes.push(noteFor(filter.layerId, filter.field, 'filter', 'Text'))
  return notes
}
