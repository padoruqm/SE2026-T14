<script setup lang="ts">
import ModalDialog from './ModalDialog.vue'

defineProps<{
  title: string
  confirmLabel: string
  busy?: boolean
  error?: string | null
}>()

const emit = defineEmits<{ confirm: []; close: [] }>()
</script>

<template>
  <ModalDialog :title="title" width="26rem" :dismissible="!busy" @close="emit('close')">
    <p><slot /></p>
    <p v-if="error" class="error-text" role="alert">{{ error }}</p>
    <template #footer>
      <button type="button" :disabled="busy" autofocus @click="emit('close')">Cancel</button>
      <button type="button" class="danger" :disabled="busy" @click="emit('confirm')">
        {{ busy ? 'Deleting…' : confirmLabel }}
      </button>
    </template>
  </ModalDialog>
</template>

<style scoped>
.error-text {
  margin-top: var(--space-2);
}
</style>
