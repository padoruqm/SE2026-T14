<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'

import type { CropBounds } from './cropBounds'
import type { CropOutputFormat, CropRequestState } from './useCropRequest'

const props = defineProps<{
  /** The valid region to crop, or null while there is none. */
  bounds: CropBounds | null
  state: CropRequestState
  progress: number | null
  resultId: string | null
  error: string | null
  retryable: boolean
}>()

const emit = defineEmits<{
  submit: [format: CropOutputFormat]
  retry: []
}>()

const format = ref<CropOutputFormat>('laz')

const busy = computed(
  () => props.state === 'submitting' || props.state === 'queued' || props.state === 'running',
)
const canSubmit = computed(() => props.bounds !== null && !busy.value)
const statusText = computed(() => {
  switch (props.state) {
    case 'submitting':
      return 'Sending the crop request…'
    case 'queued':
      return 'Crop queued…'
    case 'running':
      return props.progress === null ? 'Cropping…' : `Cropping… ${props.progress}%`
    case 'succeeded':
      return 'Crop complete. The original point cloud is unchanged.'
    default:
      return ''
  }
})
</script>

<template>
  <section class="crop-request" aria-labelledby="crop-request-heading">
    <h3 id="crop-request-heading">Crop</h3>

    <label class="crop-format">
      <span>Output format</span>
      <select v-model="format" :disabled="busy">
        <option value="laz">LAZ (compressed)</option>
        <option value="las">LAS</option>
      </select>
    </label>

    <button
      type="button"
      class="primary"
      :disabled="!canSubmit"
      aria-describedby="crop-request-hint"
      @click="emit('submit', format)"
    >
      Crop point cloud
    </button>
    <p v-if="!bounds" id="crop-request-hint" class="muted">Select a valid region to crop.</p>

    <div role="status" class="crop-request-status">
      <p v-if="statusText">{{ statusText }}</p>
      <progress
        v-if="state === 'running' && progress !== null"
        :value="progress"
        max="100"
        aria-label="Crop progress"
      />
      <RouterLink v-if="state === 'succeeded' && resultId" :to="`/viewer/${resultId}`">
        Open the cropped point cloud
      </RouterLink>
    </div>

    <div v-if="state === 'failed' && error" class="crop-request-failure">
      <p role="alert" class="error-text">{{ error }}</p>
      <button v-if="retryable" type="button" @click="emit('retry')">Try again</button>
    </div>
  </section>
</template>

<style scoped>
.crop-request {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: var(--space-3);
}

.crop-request h3 {
  margin-bottom: 0;
}

.crop-format {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  color: var(--color-text-muted);
  font-size: var(--text-xs);
}

.crop-format select {
  color: var(--color-text);
  font-size: var(--text-sm);
}

.crop-request-status {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

/* Stays in the page as a live region without adding a gap while empty. */
.crop-request-status:empty {
  position: absolute;
}

.crop-request-failure {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--space-2);
}
</style>
