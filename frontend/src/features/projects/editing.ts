import { ref } from 'vue'

/**
 * The project the person chose to edit (Edit on the map or in 3D), shared by both pages so
 * moving between them keeps editing on. Looking at a project never sets it; only Edit does.
 */
export const editingProject = ref<string | null>(null)
