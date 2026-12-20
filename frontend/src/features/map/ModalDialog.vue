<script setup lang="ts">
import { nextTick, onMounted, useTemplateRef } from 'vue'

import MapIcon from './MapIcon.vue'

const props = withDefaults(
  defineProps<{ title: string; width?: string; dismissible?: boolean }>(),
  { width: '34rem', dismissible: true },
)
const emit = defineEmits<{ close: [] }>()

const dialog = useTemplateRef('dialog')
const titleId = `dialog-title-${Math.random().toString(36).slice(2, 8)}`

function requestClose(): void {
  if (props.dismissible) emit('close')
}

onMounted(async () => {
  await nextTick()
  const target = dialog.value?.querySelector<HTMLElement>('[autofocus], input, select')
  ;(target ?? dialog.value)?.focus()
})

function onKeydown(event: KeyboardEvent): void {
  if (event.key === 'Escape') {
    event.stopPropagation()
    requestClose()
    return
  }
  if (event.key !== 'Tab' || !dialog.value) return
  const focusable = [
    ...dialog.value.querySelectorAll<HTMLElement>(
      'button:not(:disabled), input:not(:disabled), select:not(:disabled), a[href]',
    ),
  ]
  const first = focusable[0]
  const last = focusable[focusable.length - 1]
  if (!first || !last) return
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first.focus()
  }
}
</script>

<template>
  <div class="modal-backdrop" @mousedown.self="requestClose">
    <div
      ref="dialog"
      class="modal"
      role="dialog"
      aria-modal="true"
      :aria-labelledby="titleId"
      :style="{ '--modal-w': width }"
      tabindex="-1"
      @keydown="onKeydown"
    >
      <header class="modal-header">
        <h2 :id="titleId">{{ title }}</h2>
        <button
          v-if="dismissible"
          type="button"
          class="ghost icon-only"
          aria-label="Close"
          @click="requestClose"
        >
          <MapIcon name="close" />
        </button>
      </header>
      <div class="modal-body"><slot /></div>
      <footer v-if="$slots.footer" class="modal-footer"><slot name="footer" /></footer>
    </div>
  </div>
</template>

<style scoped>
.modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 1000;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: var(--space-4);
  background: var(--color-overlay);
}

.modal {
  display: flex;
  flex-direction: column;
  width: min(100%, var(--modal-w));
  max-height: 100%;
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius-lg);
  background: var(--color-surface);
  box-shadow: 0 16px 48px rgb(0 0 0 / 55%);
}

.modal:focus {
  outline: none;
}

.modal-header {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  padding: var(--space-3) var(--space-4);
  border-bottom: 1px solid var(--color-border);
}

.modal-header h2 {
  font-size: var(--text-lg);
}

.icon-only {
  min-width: var(--control-h);
  padding: 0;
}

.modal-body {
  flex: 1 1 auto;
  min-height: 0;
  padding: var(--space-4);
  overflow-y: auto;
}

.modal-footer {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: var(--space-2);
  padding: var(--space-3) var(--space-4);
  border-top: 1px solid var(--color-border);
}
</style>
