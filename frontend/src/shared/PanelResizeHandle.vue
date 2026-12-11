<script setup lang="ts">
/** The left edge of a side panel, with a white nub in the middle: drag it to resize. */
defineEmits<{ start: [event: PointerEvent] }>()
</script>

<template>
  <div
    class="resize-handle"
    role="separator"
    aria-orientation="vertical"
    aria-label="Resize the panel"
    @pointerdown.prevent="$emit('start', $event)"
  >
    <span class="nub" />
  </div>
</template>

<style scoped>
/* The grab area reaches over the panel's edge; the nub floats over the map, a few pixels away
   from the panel, so it never reads as part of the panel's own controls. */
.resize-handle {
  position: absolute;
  top: 0;
  bottom: 0;
  left: -20px;
  z-index: 10;
  width: 22px;
  cursor: col-resize;
  touch-action: none;
}
.nub {
  position: absolute;
  top: 50%;
  left: 4px;
  width: 6px;
  height: 52px;
  border-radius: 3px;
  background: #fff;
  opacity: 0.8;
  transform: translateY(-50%);
  box-shadow:
    0 0 0 1px rgb(0 0 0 / 35%),
    0 1px 6px rgb(0 0 0 / 55%);
  transition:
    opacity 0.12s,
    height 0.12s;
}
.resize-handle:hover .nub,
.resize-handle:active .nub {
  height: 72px;
  opacity: 1;
}
</style>
