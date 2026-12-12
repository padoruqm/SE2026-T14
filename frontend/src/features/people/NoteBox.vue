<script setup lang="ts">
import { ref, watch } from 'vue'

import AppIcon from '@/shared/AppIcon.vue'
import { describeApiError } from '@/shared/apiErrors'

/**
 * A free note on a project or a site: everyone reads it; an editor who holds the lock writes it.
 * `save` gets the new text ("" clears the note).
 */
const props = defineProps<{
  note: string | null | undefined
  /** May write now (editor with the lock). */
  canEdit: boolean
  /** An editor without the lock: show why it is shut. */
  editor: boolean
  save: (note: string) => Promise<unknown>
}>()

const editing = ref(false)
const text = ref(props.note ?? '')
const busy = ref(false)
const error = ref<string | null>(null)
watch(
  () => props.note,
  (note) => {
    if (!editing.value) text.value = note ?? ''
  },
)
watch(
  () => props.canEdit,
  (can) => {
    if (!can) editing.value = false
  },
)

async function submit(): Promise<void> {
  busy.value = true
  error.value = null
  try {
    await props.save(text.value.trim())
    editing.value = false
  } catch (caught) {
    error.value = describeApiError(caught)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="note-box" aria-label="Note">
    <div class="head">
      <h3>Note</h3>
      <button
        v-if="(canEdit || editor) && !editing"
        type="button"
        class="small"
        :disabled="!canEdit"
        :title="canEdit ? 'Write the note' : 'Press Edit first'"
        @click="editing = true"
      >
        <AppIcon name="pencil" :size="14" /> {{ note ? 'Edit' : 'Add' }}
      </button>
    </div>
    <form v-if="editing" class="form" @submit.prevent="submit">
      <textarea v-model="text" rows="4" maxlength="4000" :disabled="busy" />
      <div class="actions">
        <button type="submit" class="primary small" :disabled="busy">
          <AppIcon name="check" :size="14" /> Save
        </button>
        <button type="button" class="small" :disabled="busy" @click="editing = false">
          Cancel
        </button>
      </div>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
    </form>
    <p v-else-if="note" class="text">{{ note }}</p>
    <p v-else class="muted">No note.</p>
  </section>
</template>

<style scoped>
.note-box {
  display: grid;
  gap: var(--space-1);
}
.head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
h3 {
  margin: 0;
  font-size: var(--text-xs);
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--color-text-muted);
}
.text {
  margin: 0;
  padding: var(--space-2);
  border-left: 3px solid var(--color-accent);
  background: var(--color-row-alt);
  font-size: var(--text-sm);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.form {
  display: grid;
  gap: var(--space-2);
}
textarea {
  width: 100%;
  resize: vertical;
  font: inherit;
}
.actions {
  display: flex;
  gap: var(--space-2);
}
.small {
  min-height: 1.75rem;
  padding: 0 var(--space-2);
  font-size: var(--text-sm);
}
.muted {
  margin: 0;
  color: var(--color-text-muted);
  font-size: var(--text-sm);
}
.error {
  margin: 0;
  color: var(--color-danger);
}
</style>
