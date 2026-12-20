<script setup lang="ts">
import { computed, ref } from 'vue'

import { formatArea } from './format'
import ModalDialog from './ModalDialog.vue'
import { SITE_AREA_WARNING_KM2 } from './siteGeometry'

const NAME_MAX = 80

const props = defineProps<{
  title: string
  confirmLabel: string
  initialName: string
  areaKm2?: number | null
  busy?: boolean
  error?: string | null
}>()

const emit = defineEmits<{ submit: [name: string]; close: [] }>()

const name = ref(props.initialName)
const trimmed = computed(() => name.value.trim())
const invalid = computed(() => trimmed.value.length === 0 || trimmed.value.length > NAME_MAX)
const large = computed(() => (props.areaKm2 ?? 0) > SITE_AREA_WARNING_KM2)

function submit(): void {
  if (!invalid.value && !props.busy) emit('submit', trimmed.value)
}
</script>

<template>
  <ModalDialog :title="title" width="26rem" :dismissible="!busy" @close="emit('close')">
    <form id="site-name-form" class="name-form" @submit.prevent="submit">
      <label for="site-name">Site name</label>
      <input
        id="site-name"
        v-model="name"
        type="text"
        :maxlength="NAME_MAX"
        autocomplete="off"
        autofocus
        :disabled="busy"
      />
      <p v-if="areaKm2 != null" class="area muted">Area: about {{ formatArea(areaKm2) }}</p>
      <p v-if="large" class="warning" role="status">
        This is larger than the {{ SITE_AREA_WARNING_KM2 }} km² a site is meant to cover. Large
        sites are slow to build and to open in 3D.
      </p>
      <p v-if="error" class="error-text" role="alert">{{ error }}</p>
    </form>
    <template #footer>
      <button type="button" :disabled="busy" @click="emit('close')">Cancel</button>
      <button type="submit" form="site-name-form" class="primary" :disabled="invalid || busy">
        {{ busy ? 'Saving…' : confirmLabel }}
      </button>
    </template>
  </ModalDialog>
</template>

<style scoped>
.name-form {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

label {
  color: var(--color-text-muted);
  font-size: var(--text-sm);
  font-weight: 600;
}

.area {
  font-size: var(--text-sm);
}

.warning {
  padding: var(--space-2) var(--space-3);
  border-left: 3px solid var(--color-warning);
  border-radius: var(--radius-sm);
  background: var(--color-surface-raised);
  font-size: var(--text-sm);
}
</style>
