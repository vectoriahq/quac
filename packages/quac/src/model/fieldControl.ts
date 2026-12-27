/**
 * How the edit form draws a field's list of choices, as `quac:control` names
 * it: a row of `buttons`, a `dropdown`, or `suggestions`, a list that also
 * accepts typed text. The schema's `quac:control` lists the same values.
 */
export const FIELD_CONTROLS = ['buttons', 'dropdown', 'suggestions'] as const

export type FieldControl = typeof FIELD_CONTROLS[number]

/** The control `value` names, spelled exactly, or null where it names none. */
export function readFieldControl(value: unknown): FieldControl | null {
  return FIELD_CONTROLS.find((control) => control === value) ?? null
}
