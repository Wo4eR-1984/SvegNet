from PIL import Image, ImageDraw, ImageFont
import os

def create_icon(size, filename):
    """Создать простую иконку"""
    img = Image.new('RGB', (size, size), '#1a73e8')
    draw = ImageDraw.Draw(img)
    
    # Рисуем простой круг
    padding = size // 4
    draw.ellipse([padding, padding, size - padding, size - padding], fill='white')
    
    font = ImageFont.truetype('arial.ttf', size // 3)
    draw.text((size // 2, size // 2), fill='#1a73e8', anchor='mm', font=font, text="SN")
    
    os.makedirs('static/icons', exist_ok=True)
    img.save(os.path.join('static/icons', filename))
    print(f'Created: {filename}')

sizes = [72, 96, 128, 144, 152, 167, 180, 192, 384, 512]
for size in sizes:
    create_icon(size, f'icon-{size}x{size}.png')

create_icon(72, 'badge-72x72.png')
print('All icons created!')