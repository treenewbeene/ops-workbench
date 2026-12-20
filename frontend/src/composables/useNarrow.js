import { onBeforeUnmount, onMounted, ref } from 'vue'

// 屏幕宽度不到 992px（手机、窄窗口）时，页面切换成紧凑布局
const media = window.matchMedia('(max-width: 991px)')

/** 当前是不是窄屏。窗口大小变化时会自动更新 */
export function useNarrow() {
  const narrow = ref(media.matches)
  const update = (event) => {
    narrow.value = event.matches
  }
  onMounted(() => media.addEventListener('change', update))
  onBeforeUnmount(() => media.removeEventListener('change', update))
  return narrow
}
