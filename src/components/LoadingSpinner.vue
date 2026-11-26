<script setup lang="ts">
withDefaults(defineProps<{ size?: number }>(), { size: 16 })
</script>

<template>
  <span class="loading-spinner" aria-hidden="true" :style="{ width: size + 'px', height: size + 'px' }"></span>
</template>

<style scoped>
.loading-spinner { display: inline-block; flex: none; box-sizing: border-box; border: 2px solid currentColor; border-right-color: transparent; border-radius: 50%; vertical-align: middle; animation: loading-spin .8s linear infinite; }
@keyframes loading-spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .loading-spinner { animation: none; border-style: dotted; border-right-color: currentColor; } }
</style>
