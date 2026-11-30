<script setup lang="ts">
import UploadForm from './UploadForm.vue'
</script>

<template>
  <section class="upload-page">
    <div class="upload-card">
      <h1>Upload point cloud</h1>
      <p class="muted">Upload a LAS or LAZ file to start exploring it.</p>
      <UploadForm />
    </div>
  </section>
</template>

<style scoped>
.upload-page {
  display: flex;
  justify-content: center;
  padding: var(--space-6) var(--space-4);
}

.upload-card {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  align-self: flex-start;
  width: min(100%, 32rem);
  margin-top: 6vh;
  padding: var(--space-5);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-lg);
  background: var(--color-surface);
  box-shadow: 0 8px 30px rgb(0 0 0 / 35%);
}

.upload-card h1 {
  font-size: var(--text-xl);
}

.upload-card :deep(.upload-form) {
  margin-top: var(--space-3);
}

@media (max-width: 479px) {
  .upload-page {
    padding: var(--space-4) var(--space-3);
  }

  .upload-card {
    margin-top: 0;
    padding: var(--space-4);
  }
}
</style>
