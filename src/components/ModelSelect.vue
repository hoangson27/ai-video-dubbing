<script setup lang="ts">
const model = defineModel<string>({ required: true })
defineProps<{ names?: string[] | null; whisper?: boolean }>()
</script>

<template>
  <select v-model="model" :disabled="!names?.length">
    <option v-if="!names?.includes(model)" :value="model" disabled>{{ model }} (đang chọn)</option>
    <option v-for="name in names" :key="name" :value="name">
      {{ name }}{{ whisper && name.endsWith('.en') ? ' (chỉ tiếng Anh)' : '' }}
    </option>
  </select>
</template>
