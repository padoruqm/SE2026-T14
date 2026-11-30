<script setup lang="ts">
import { computed, ref } from 'vue'

import AppIcon from '@/shared/AppIcon.vue'

import { useUpload } from './useUpload'
import { validateUploadFile } from './uploadValidation'

const { status, error, result, progress, upload, retryConversion, reset } = useUpload()
const selectedFile = ref<File | null>(null)
const validationError = ref<string | null>(null)

const isUploading = computed(() => status.value === 'uploading')
const isProcessing = computed(() => status.value === 'queued' || status.value === 'running')
const message = computed(() => validationError.value ?? error.value)

function onFileChange(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0] ?? null
  reset()
  selectedFile.value = file
  validationError.value = file ? validateUploadFile(file) : null
}

function formatSize(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function submit() {
  if (selectedFile.value && !validationError.value) upload(selectedFile.value)
}

function retry() {
  if (result.value) retryConversion()
  else submit()
}
</script>

<template>
  <form class="upload-form" @submit.prevent="submit">
    <div
      class="dropzone"
      :class="{ invalid: !!validationError, disabled: isUploading || isProcessing }"
    >
      <input
        id="point-cloud-file"
        class="dropzone-input"
        type="file"
        accept=".las,.laz"
        :disabled="isUploading || isProcessing"
        @change="onFileChange"
      />
      <AppIcon :name="selectedFile ? 'file' : 'upload'" :size="28" />
      <label for="point-cloud-file" class="dropzone-title">Point cloud file (.las, .laz)</label>
      <span v-if="selectedFile" class="dropzone-file">
        {{ selectedFile.name }} · {{ formatSize(selectedFile.size) }}
      </span>
      <span v-else class="muted">Drag a file here or click to browse</span>
    </div>

    <button
      type="submit"
      class="primary"
      :disabled="!selectedFile || !!validationError || isUploading || isProcessing"
    >
      {{ isUploading ? 'Uploading…' : isProcessing ? 'Converting…' : 'Upload' }}
    </button>

    <div aria-live="polite" class="upload-feedback">
      <p v-if="message" role="alert" class="error-text">{{ message }}</p>
      <div v-if="status === 'failed' || status === 'error'">
        <button type="button" @click="retry">Try again</button>
      </div>
      <p v-if="status === 'queued'" role="status">Conversion queued…</p>
      <p v-if="status === 'running'" role="status">Conversion in progress…</p>
      <progress
        v-if="isProcessing && progress !== null"
        :value="progress"
        max="100"
        aria-label="Conversion progress"
      />
      <p v-if="isProcessing && progress !== null" class="muted">{{ progress }}%</p>
      <p v-if="status === 'done' && result" role="status" class="upload-done">
        Conversion complete for {{ result.filename }} (ID: {{ result.id }}).
      </p>
    </div>
  </form>
</template>

<style scoped>
.upload-form {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}

.dropzone {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-1);
  padding: var(--space-6) var(--space-4);
  border: 1.5px dashed var(--color-border-strong);
  border-radius: var(--radius-lg);
  background: var(--color-bg);
  color: var(--color-text-muted);
  text-align: center;
  transition:
    border-color 0.12s,
    background-color 0.12s;
}

.dropzone:hover:not(.disabled),
.dropzone:focus-within {
  border-color: var(--color-accent);
  background: var(--color-surface-raised);
}

.dropzone:has(:focus-visible) {
  box-shadow: var(--focus-ring);
}

.dropzone.invalid {
  border-color: var(--color-danger);
}

.dropzone.disabled {
  opacity: 0.6;
}

/* The real input covers the zone, so clicking and dropping a file both reach it. */
.dropzone-input {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  opacity: 0;
  cursor: pointer;
}

.dropzone-input:disabled {
  cursor: not-allowed;
}

.dropzone-title {
  margin-top: var(--space-2);
  color: var(--color-text);
  font-weight: 600;
}

.dropzone-file {
  max-width: 100%;
  color: var(--color-accent);
  overflow-wrap: anywhere;
}

.upload-feedback {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

.upload-feedback:empty {
  position: absolute;
}

.upload-feedback > div {
  display: flex;
}

.upload-done {
  color: var(--color-success);
}
</style>
