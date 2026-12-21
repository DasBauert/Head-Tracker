/**
 * Evaluation of the settings JSON schema (pydantic) for the generated form.
 * The backend additionally delivers per field: group, apply
 * (live/restart/mixed), optional widget (camera/zones/rig) and labels (tuples).
 */

export interface JsonSchema {
  type?: string
  title?: string
  description?: string
  default?: unknown
  enum?: unknown[]
  minimum?: number
  maximum?: number
  exclusiveMinimum?: number
  exclusiveMaximum?: number
  prefixItems?: JsonSchema[]
  items?: JsonSchema
  anyOf?: JsonSchema[]
  $ref?: string
  properties?: Record<string, JsonSchema>
  $defs?: Record<string, JsonSchema>
  // project metadata (see backend/ps3eye/common/settings_base.py)
  group?: string
  apply?: ApplyMode
  widget?: string
  labels?: string[]
}

export type ApplyMode = 'live' | 'restart' | 'mixed'

export type FieldKind =
  | 'boolean'
  | 'integer'
  | 'number'
  | 'string'
  | 'enum'
  | 'tuple'
  | 'camera'
  | 'zones'
  | 'rig'
  | 'unknown'

export interface FieldDef {
  key: string
  title: string
  description?: string
  group: string
  apply: ApplyMode
  kind: FieldKind
  nullable: boolean
  /** resolved schema (without $ref/anyOf-null) */
  schema: JsonSchema
}

/** Resolve $ref; metadata at the reference (title, group, ...) take precedence. */
export function resolveRef(root: JsonSchema, schema: JsonSchema): JsonSchema {
  if (!schema.$ref) return schema
  const name = schema.$ref.split('/').pop()!
  const target = root.$defs?.[name] ?? {}
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  const { $ref, ...own } = schema
  return { ...target, ...own }
}

/** anyOf: [X, {type: null}] -> X, nullable */
export function unwrapNullable(
  root: JsonSchema,
  schema: JsonSchema
): { schema: JsonSchema; nullable: boolean } {
  if (schema.anyOf) {
    const nonNull = schema.anyOf.filter((s) => s.type !== 'null')
    if (nonNull.length === 1) {
      // eslint-disable-next-line @typescript-eslint/no-unused-vars
      const { anyOf, ...own } = schema
      return {
        schema: { ...resolveRef(root, nonNull[0]), ...own },
        nullable: nonNull.length < schema.anyOf.length
      }
    }
  }
  return { schema: resolveRef(root, schema), nullable: false }
}

function kindOf(schema: JsonSchema): FieldKind {
  if (schema.widget === 'camera') return 'camera'
  if (schema.widget === 'zones') return 'zones'
  if (schema.widget === 'rig') return 'rig'
  if (schema.enum) return 'enum'
  if (schema.type === 'array' && schema.prefixItems) return 'tuple'
  if (
    schema.type === 'boolean' ||
    schema.type === 'integer' ||
    schema.type === 'number' ||
    schema.type === 'string'
  ) {
    return schema.type
  }
  return 'unknown'
}

export function fieldsOf(root: JsonSchema): FieldDef[] {
  return Object.entries(root.properties ?? {}).map(([key, raw]) => {
    const { schema, nullable } = unwrapNullable(root, raw)
    return {
      key,
      title: schema.title ?? key,
      description: schema.description,
      group: schema.group ?? 'Other',
      apply: schema.apply ?? 'live',
      kind: kindOf(schema),
      nullable,
      schema
    }
  })
}

/** Fields by group, in the order of first appearance (= order in the model). */
export function groupFields(fields: FieldDef[]): { group: string; fields: FieldDef[] }[] {
  const groups = new Map<string, FieldDef[]>()
  for (const field of fields) {
    if (!groups.has(field.group)) groups.set(field.group, [])
    groups.get(field.group)!.push(field)
  }
  return [...groups].map(([group, list]) => ({ group, fields: list }))
}

/** Lower/upper limit of a number (incl. exclusive*), for input hints. */
export function numberBounds(schema: JsonSchema): {
  min?: number
  max?: number
  exclusiveMin: boolean
} {
  return {
    min: schema.minimum ?? schema.exclusiveMinimum,
    max: schema.maximum ?? schema.exclusiveMaximum,
    exclusiveMin: schema.exclusiveMinimum !== undefined
  }
}

/** Checks a number against the schema limits - for immediate feedback before saving. */
export function numberError(schema: JsonSchema, value: number): string | null {
  if (schema.type === 'integer' && !Number.isInteger(value)) return 'whole number'
  if (schema.minimum !== undefined && value < schema.minimum) return `≥ ${schema.minimum}`
  if (schema.maximum !== undefined && value > schema.maximum) return `≤ ${schema.maximum}`
  if (schema.exclusiveMinimum !== undefined && value <= schema.exclusiveMinimum)
    return `> ${schema.exclusiveMinimum}`
  if (schema.exclusiveMaximum !== undefined && value >= schema.exclusiveMaximum)
    return `< ${schema.exclusiveMaximum}`
  return null
}

export function sameValue(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b)
}

/** DOM id of a group card (for the jump navigation). */
export function groupId(group: string): string {
  return `group-${group.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`
}
