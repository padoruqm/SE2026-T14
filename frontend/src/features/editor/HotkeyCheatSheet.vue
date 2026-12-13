<script setup lang="ts">
import { computed, onMounted, ref, useTemplateRef } from 'vue'

import AppIcon from '@/shared/AppIcon.vue'

import { HOTKEYS, TOOL_KEYS, cheatSheet, type HotkeyGroup } from './hotkeys'

defineEmits<{ close: [] }>()

const groups = cheatSheet()
const closeButton = useTemplateRef<HTMLButtonElement>('closeButton')
onMounted(() => closeButton.value?.focus())

/** One keycap of the drawn keyboard: `id` is the key it stands for, `w` its width in units. */
interface Cap {
  id: string
  label: string
  w?: number
}
const ROWS: Cap[][] = [
  [
    { id: 'esc', label: 'Esc', w: 1.25 },
    ...'1234567890'.split('').map((k) => ({ id: k, label: k })),
    { id: '-', label: '-' },
    { id: '=', label: '=' },
    { id: 'backspace', label: '⌫ Back', w: 1.75 },
  ],
  [
    { id: 'tab', label: 'Tab', w: 1.5 },
    ...'qwertyuiop'.split('').map((k) => ({ id: k, label: k.toUpperCase() })),
    { id: '[', label: '[' },
    { id: ']', label: ']' },
    { id: '\\', label: '\\', w: 1.5 },
  ],
  [
    { id: 'caps', label: 'Caps', w: 1.75 },
    ...'asdfghjkl'.split('').map((k) => ({ id: k, label: k.toUpperCase() })),
    { id: ';', label: ';' },
    { id: "'", label: "'" },
    { id: 'enter', label: 'Enter', w: 2.25 },
  ],
  [
    { id: 'shift', label: 'Shift', w: 2.25 },
    ...'zxcvbnm'.split('').map((k) => ({ id: k, label: k.toUpperCase() })),
    { id: ',', label: ',' },
    { id: '.', label: '.' },
    { id: '/', label: '/ ?' },
    { id: 'shift-r', label: 'Shift', w: 2.75 },
  ],
  [
    { id: 'ctrl', label: 'Ctrl', w: 1.5 },
    { id: 'alt', label: 'Alt', w: 1.5 },
    { id: 'space', label: '', w: 7 },
    { id: 'alt-r', label: 'Alt', w: 1.5 },
    { id: 'ctrl-r', label: 'Ctrl', w: 1.5 },
  ],
]

/** What each keycap does: from the hotkeys list, the tool keys and Alt (scroll, click). */
const bound = computed(() => {
  const map = new Map<string, { group: HotkeyGroup; label: string }[]>()
  const add = (id: string, group: HotkeyGroup, label: string) =>
    map.set(id, [...(map.get(id) ?? []), { group, label }])
  for (const hotkey of HOTKEYS)
    add(hotkey.keys === '?' ? '/' : hotkey.keys, hotkey.group, hotkey.label)
  for (const key of TOOL_KEYS) add(key.display.toLowerCase(), key.group, key.label)
  add('alt', 'Display', 'Alt + scroll: point size; Alt + click on a legend row: only that class')
  return map
})

const hovered = ref<string | null>(null)
const title = (cap: Cap) =>
  bound.value
    .get(cap.id)
    ?.map((entry) => entry.label)
    .join(' · ')
const groupOf = (cap: Cap) => bound.value.get(cap.id)?.[0]?.group.toLowerCase()
/** The keycap a cheat-sheet row is about, to light it up while the row is hovered. */
function capFor(display: string): string {
  const key = display.split(' + ')[0]!.toLowerCase()
  return key === '?' ? '/' : key
}
</script>

<template>
  <div class="backdrop" @click.self="$emit('close')" @keydown.esc="$emit('close')">
    <div class="sheet" role="dialog" aria-modal="true" aria-labelledby="cheat-title">
      <div class="sheet-head">
        <h2 id="cheat-title">Hotkeys</h2>
        <button ref="closeButton" type="button" @click="$emit('close')">
          <AppIcon name="close" /> Close
        </button>
      </div>

      <div class="keyboard" aria-hidden="true">
        <div v-for="(row, index) in ROWS" :key="index" class="key-row">
          <span
            v-for="cap in row"
            :key="cap.id"
            class="cap"
            :class="[groupOf(cap), { bound: bound.has(cap.id), lit: hovered === cap.id }]"
            :style="{ flexGrow: cap.w ?? 1 }"
            :title="title(cap)"
            @mouseenter="hovered = cap.id"
            @mouseleave="hovered = null"
            >{{ cap.label }}</span
          >
        </div>
      </div>
      <ul class="legend">
        <li class="camera">Camera</li>
        <li class="display">Display</li>
        <li class="tools">Tools</li>
        <li class="panels">Panels</li>
      </ul>

      <div class="groups">
        <section
          v-for="group in groups"
          :key="group.group"
          :aria-label="group.group"
          :class="`group-${group.group.toLowerCase()}`"
        >
          <h3 :class="group.group.toLowerCase()">{{ group.group }}</h3>
          <dl>
            <div
              v-for="row in group.rows"
              :key="row.label"
              class="row"
              :class="{ lit: hovered === capFor(row.display) }"
              @mouseenter="hovered = capFor(row.display)"
              @mouseleave="hovered = null"
            >
              <dt>
                <kbd v-for="part in row.display.split(' + ')" :key="part">{{ part }}</kbd>
              </dt>
              <dd>{{ row.label }}</dd>
            </div>
          </dl>
        </section>
      </div>
      <p class="muted note">Hotkeys do not work while you type in a field.</p>
    </div>
  </div>
</template>

<style scoped>
.backdrop {
  position: absolute;
  inset: 0;
  z-index: 5;
  display: grid;
  place-items: center;
  padding: var(--space-4);
  background: rgb(5 7 10 / 60%);
}

.sheet {
  --camera: #4c9aff;
  --display: #b083f0;
  --tools: #ff9f43;
  --panels: #3ecf8e;

  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  width: min(100%, 50rem);
  max-height: 100%;
  padding: var(--space-4) var(--space-5);
  overflow-y: auto;
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius-lg);
  background: var(--color-surface);
  box-shadow: 0 12px 40px rgb(0 0 0 / 55%);
}

.sheet-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

h2 {
  font-size: var(--text-lg);
}

/* The drawn keyboard: a plate with keycaps; bound keys take their group's colour. */
.keyboard {
  display: grid;
  gap: 5px;
  padding: 10px;
  border-radius: 10px;
  background: linear-gradient(180deg, #1b2129, #12161c);
  box-shadow:
    inset 0 1px 0 rgb(255 255 255 / 6%),
    0 4px 14px rgb(0 0 0 / 45%);
}

.key-row {
  display: flex;
  gap: 5px;
}

.cap {
  flex: 1 1 0;
  display: grid;
  place-items: center;
  min-width: 0;
  height: 2.1rem;
  border: 1px solid #2b333d;
  border-bottom: 3px solid #0b0e12;
  border-radius: 6px;
  background: linear-gradient(180deg, #2a313a, #222830);
  color: #6f7a87;
  font: 600 var(--text-xs) var(--font-mono);
  white-space: nowrap;
  overflow: hidden;
  user-select: none;
}

.cap.bound {
  color: #0b0e12;
  cursor: help;
}

.cap.bound.camera {
  border-color: var(--camera);
  background: linear-gradient(180deg, #7ab6ff, var(--camera));
}
.cap.bound.display {
  border-color: var(--display);
  background: linear-gradient(180deg, #cba8f7, var(--display));
}
.cap.bound.tools {
  border-color: var(--tools);
  background: linear-gradient(180deg, #ffc285, var(--tools));
}
.cap.bound.panels {
  border-color: var(--panels);
  background: linear-gradient(180deg, #7fe3b4, var(--panels));
}

.cap.lit {
  outline: 2px solid #fff;
  outline-offset: 1px;
  filter: brightness(1.15);
  transform: translateY(1px);
}

.legend {
  display: flex;
  gap: var(--space-4);
  margin: 0;
  padding: 0;
  list-style: none;
  font-size: var(--text-xs);
}

.legend li::before,
h3::before {
  content: '';
  display: inline-block;
  width: 10px;
  height: 10px;
  margin-right: 6px;
  border-radius: 3px;
  vertical-align: -1px;
}
.camera::before {
  background: var(--camera);
}
.display::before {
  background: var(--display);
}
.tools::before {
  background: var(--tools);
}
.panels::before {
  background: var(--panels);
}

.groups {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(20rem, 1fr));
  gap: var(--space-3) var(--space-5);
}

h3 {
  margin-bottom: var(--space-2);
  color: var(--color-text-muted);
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}

dl {
  display: grid;
  margin: 0;
}

.row {
  display: grid;
  grid-template-columns: 7.5rem minmax(0, 1fr);
  gap: var(--space-3);
  align-items: center;
  padding: 3px var(--space-2);
  border-radius: var(--radius-sm);
}

.row:nth-child(even) {
  background: var(--color-row-alt);
}

.group-camera {
  --group: var(--camera);
}
.group-display {
  --group: var(--display);
}
.group-tools {
  --group: var(--tools);
}
.group-panels {
  --group: var(--panels);
}

/* The row of the hovered key (or the hovered row): its group's colour, clearly. */
.row.lit {
  background: color-mix(in srgb, var(--group) 30%, transparent);
  box-shadow: inset 3px 0 0 var(--group);
}

.row.lit dd {
  color: #fff;
  /* Bold look without bold metrics: a heavier weight would rewrap long labels and resize the sheet. */
  text-shadow:
    0.35px 0 0 currentColor,
    -0.35px 0 0 currentColor;
}

.row.lit kbd {
  border-color: var(--group);
  background: var(--group);
  color: #0b0e12;
}

dt {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
}

dd {
  margin: 0;
  font-size: var(--text-sm);
}

kbd {
  min-width: 1.5rem;
  padding: 0 var(--space-2);
  border: 1px solid var(--color-border-strong);
  border-bottom-width: 2px;
  border-radius: var(--radius-sm);
  background: var(--color-surface-raised);
  font: var(--text-sm) var(--font-mono);
  text-align: center;
}

.note {
  font-size: var(--text-sm);
}
</style>
