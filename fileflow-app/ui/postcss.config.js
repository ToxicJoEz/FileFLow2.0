import tailwindcss from 'tailwindcss'
import autoprefixer from 'autoprefixer'
import themeAccents from './theme-accents.postcss.js'

export default {
  plugins: [tailwindcss(), autoprefixer(), themeAccents()],
}
