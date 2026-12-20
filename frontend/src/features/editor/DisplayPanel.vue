<script setup lang="ts">
import { computed } from 'vue'

import { COLOR_MODE_OPTIONS, type ColorMode } from '@/features/viewer/colorModes'
import { COLOR_RAMPS, rampCss, type ColorRamp } from '@/features/viewer/colorRamps'
import {
  EDL_RADIUS_RANGE,
  EDL_STRENGTH_RANGE,
  POINT_BUDGETS,
  POINT_SIZE_RANGE,
  type EdlSettings,
  type ViewerSettings,
} from '@/features/viewer/viewerSettings'
import { LIGHT_POINT_BUDGET } from '@/features/viewer/deviceProfile'
import { SCENE_BACKGROUNDS, type SceneBackground } from '@/features/viewer/sceneBackground'

const props = defineProps<{
  colorMode: ColorMode
  disabledColorModes: ColorMode[]
  pointSize: number
  edl: EdlSettings
  edlSupported: boolean
  pointBudget: number
  /** The full elevation range of the cloud; `null` until it has loaded. */
  elevationBounds: [number, number] | null
  /** The range in use; `null` shows all of `elevationBounds`. */
  elevationRange: [number, number] | null
  /** The colours of Elevation. */
  colorRamp: ColorRamp
  disabled?: boolean
  /** Why the budget started at Light on this device, shown while it still is. */
  autoBudgetReason?: string | null
  /** The same for every site and viewer (kept in this browser). */
  background: SceneBackground
}>()

const emit = defineEmits<{
  'update:colorMode': [mode: ColorMode]
  'update:pointSize': [size: number]
  'update:background': [background: SceneBackground]
  change: [patch: Partial<ViewerSettings>]
}>()

const range = computed<[number, number]>(
  () => props.elevationRange ?? props.elevationBounds ?? [0, 0],
)
const rangeStep = computed(() => {
  const [min, max] = props.elevationBounds ?? [0, 0]
  return max - min > 200 ? 1 : 0.1
})

function onEdl(patch: Partial<EdlSettings>): void {
  emit('change', { edl: { ...props.edl, ...patch } })
}

function onRange(side: 0 | 1, event: Event): void {
  const value = Number((event.target as HTMLInputElement).value)
  const [from, to] = range.value
  emit('change', {
    elevationRange: side === 0 ? [Math.min(value, to), to] : [from, Math.max(value, from)],
  })
}

/** A ramp colours Elevation: picking one shows it. */
function pickRamp(ramp: ColorRamp): void {
  emit('change', { colorRamp: ramp })
  if (props.colorMode !== 'elevation') emit('update:colorMode', 'elevation')
}

function number(event: Event): number {
  return Number((event.target as HTMLInputElement).value)
}
</script>

<template>
  <div class="display-panel">
    <section aria-labelledby="display-colour">
      <h2 id="display-colour">Colour</h2>
      <label class="field">
        <span class="field-label">Colour by</span>
        <select
          :value="colorMode"
          :disabled="disabled"
          @change="
            emit('update:colorMode', ($event.target as HTMLSelectElement).value as ColorMode)
          "
        >
          <option
            v-for="option in COLOR_MODE_OPTIONS"
            :key="option.value"
            :value="option.value"
            :disabled="disabledColorModes.includes(option.value)"
          >
            {{ option.label
            }}{{ disabledColorModes.includes(option.value) ? ' (not in this file)' : '' }}
          </option>
        </select>
      </label>

      <label class="field">
        <span class="field-label">Elevation colours (G)</span>
        <select
          :value="colorRamp"
          :disabled="disabled"
          data-testid="color-ramp"
          @change="pickRamp(($event.target as HTMLSelectElement).value as ColorRamp)"
        >
          <option v-for="ramp in COLOR_RAMPS" :key="ramp.id" :value="ramp.id">
            {{ ramp.label }}
          </option>
        </select>
      </label>
      <span class="ramp-swatch" :style="{ background: rampCss(colorRamp) }" aria-hidden="true" />

      <fieldset
        class="range"
        data-testid="elevation-range"
        :disabled="disabled || !elevationBounds || colorMode !== 'elevation'"
        :title="colorMode !== 'elevation' ? 'Only for Colour by: Elevation' : undefined"
      >
        <legend>Elevation range</legend>
        <label class="field">
          <span class="field-label">From</span>
          <input
            type="range"
            :min="elevationBounds?.[0] ?? 0"
            :max="elevationBounds?.[1] ?? 0"
            :step="rangeStep"
            :value="range[0]"
            aria-label="Elevation range from"
            @input="onRange(0, $event)"
          />
          <span class="field-value">{{ range[0].toFixed(1) }} m</span>
        </label>
        <label class="field">
          <span class="field-label">To</span>
          <input
            type="range"
            :min="elevationBounds?.[0] ?? 0"
            :max="elevationBounds?.[1] ?? 0"
            :step="rangeStep"
            :value="range[1]"
            aria-label="Elevation range to"
            @input="onRange(1, $event)"
          />
          <span class="field-value">{{ range[1].toFixed(1) }} m</span>
        </label>
        <p class="muted hint">
          {{
            colorMode === 'elevation'
              ? 'Sets where the colours of Elevation start and end.'
              : 'Only used when colouring by Elevation.'
          }}
        </p>
        <button
          type="button"
          :disabled="disabled || elevationRange === null"
          @click="emit('change', { elevationRange: null })"
        >
          Use the full range
        </button>
      </fieldset>
    </section>

    <!-- The class filter of the view (Show classes) goes here. -->
    <slot />

    <section aria-labelledby="display-background">
      <h2 id="display-background">Background</h2>
      <div class="backgrounds" role="group" aria-label="Background">
        <button
          v-for="option in SCENE_BACKGROUNDS"
          :key="option.id"
          type="button"
          :aria-pressed="background === option.id"
          @click="emit('update:background', option.id)"
        >
          <span
            class="bg-swatch"
            :class="option.id"
            :style="{ background: option.swatch }"
            aria-hidden="true"
          />
          {{ option.label }}
        </button>
      </div>
      <p class="muted hint">
        <kbd>B</kbd> steps through them. Kept in this browser for every site.
      </p>
    </section>

    <section aria-labelledby="display-points">
      <h2 id="display-points">Points</h2>
      <label class="field">
        <span class="field-label">Point size</span>
        <input
          type="range"
          :min="POINT_SIZE_RANGE.min"
          :max="POINT_SIZE_RANGE.max"
          :step="POINT_SIZE_RANGE.step"
          :value="pointSize"
          :disabled="disabled"
          @input="emit('update:pointSize', number($event))"
        />
        <span class="field-value">{{ pointSize }}</span>
      </label>
      <p class="muted hint mouse-only">
        Alt + scroll over the 3D view also changes the point size.
      </p>
      <label class="field">
        <span class="field-label">Point budget</span>
        <select
          :value="pointBudget"
          :disabled="disabled"
          @change="emit('change', { pointBudget: number($event) })"
        >
          <option v-for="budget in POINT_BUDGETS" :key="budget.value" :value="budget.value">
            {{ budget.label }}
          </option>
        </select>
      </label>
      <p
        v-if="autoBudgetReason && pointBudget === LIGHT_POINT_BUDGET"
        class="muted hint"
        data-testid="auto-budget"
      >
        {{ autoBudgetReason }} Pick another budget above if the view stays smooth.
      </p>
    </section>

    <section aria-labelledby="display-edl">
      <h2 id="display-edl">Eye-dome lighting</h2>
      <button
        type="button"
        :aria-pressed="edl.enabled"
        :disabled="disabled || !edlSupported"
        @click="onEdl({ enabled: !edl.enabled })"
      >
        {{ edl.enabled ? 'Eye-dome lighting on' : 'Eye-dome lighting off' }}
      </button>
      <p v-if="!edlSupported" class="muted hint" role="status">
        This browser cannot draw eye-dome lighting.
      </p>
      <p v-else class="muted hint">Shades points by depth, so shapes stand out without colour.</p>
      <label class="field">
        <span class="field-label">Strength</span>
        <input
          type="range"
          :min="EDL_STRENGTH_RANGE.min"
          :max="EDL_STRENGTH_RANGE.max"
          step="0.05"
          :value="edl.strength"
          :disabled="disabled || !edl.enabled"
          @input="onEdl({ strength: number($event) })"
        />
        <span class="field-value">{{ edl.strength.toFixed(2) }}</span>
      </label>
      <label class="field">
        <span class="field-label">Radius</span>
        <input
          type="range"
          :min="EDL_RADIUS_RANGE.min"
          :max="EDL_RADIUS_RANGE.max"
          step="0.1"
          :value="edl.radius"
          :disabled="disabled || !edl.enabled"
          @input="onEdl({ radius: number($event) })"
        />
        <span class="field-value">{{ edl.radius.toFixed(1) }}</span>
      </label>
    </section>
  </div>
</template>

<style scoped>
.ramp-swatch {
  display: block;
  height: 10px;
  margin: calc(-1 * var(--space-1)) 0 var(--space-2);
  border-radius: 999px;
}
.display-panel {
  display: flex;
  flex-direction: column;
}

section {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: var(--space-3);
}

.hint {
  font-size: var(--text-sm);
}

.field {
  display: grid;
  grid-template-columns: 6.5rem minmax(0, 1fr) 4rem;
  align-items: center;
  gap: var(--space-2);
}

.field:has(select) {
  grid-template-columns: 6.5rem minmax(0, 1fr);
}

.field-label {
  color: var(--color-text-muted);
  font-size: var(--text-sm);
}

.field-value {
  font-size: var(--text-sm);
  font-variant-numeric: tabular-nums;
  text-align: right;
}

.range {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  margin: 0;
  padding: var(--space-2) var(--space-3) var(--space-3);
  border: 1px solid var(--color-border);
  border-radius: var(--radius);
}

.range legend {
  padding: 0 var(--space-1);
  font-size: var(--text-sm);
  font-weight: 600;
}

.range:disabled {
  opacity: 0.55;
}

.backgrounds {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: var(--space-2);
}

.backgrounds button {
  justify-content: flex-start;
  font-size: var(--text-sm);
}

.bg-swatch {
  flex: none;
  width: 0.875rem;
  height: 0.875rem;
  border: 1px solid var(--color-border-strong);
  border-radius: 50%;
}

.bg-swatch.gradient {
  background: radial-gradient(circle, #2a3a4a, #0b1016) !important;
}

kbd {
  padding: 0 var(--space-1);
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius-sm);
  font: var(--text-xs) var(--font-mono);
}
</style>
