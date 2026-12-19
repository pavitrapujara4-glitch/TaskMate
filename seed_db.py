
import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'kaamsathi.settings')
django.setup()

from services.models import Category, ServiceListing

cat_cleaning, _ = Category.objects.get_or_create(
    name='Cleaning',
    defaults={'description': 'Home cleaning services'}
)

cat_repair, _ = Category.objects.get_or_create(
    name='Repair',
    defaults={'description': 'Home appliance and furniture repair'}
)


services = [
    {
        'category': cat_cleaning,
        'name': 'Deep House Cleaning',
        'description': 'A thorough cleaning of all rooms including bathrooms, kitchen, and floors. Home cleaning, room cleaning, bathroom cleaning.'
    },
    {
        'category': cat_cleaning,
        'name': 'Sofa Steam Wash',
        'description': 'Professional machine dry cleaning and stain removal. Sofa washing, upholstery cleaning, couch cleaning.'
    },
    {
        'category': cat_repair,
        'name': 'Air Conditioning Repair',
        'description': 'Repair and maintenance of window or split AC units. AC not cooling, AC leaking water, AC gas, air conditioner problems.'
    },
    {
        'category': cat_repair,
        'name': 'Emergency Plumbing',
        'description': 'Repair pipes, faucets, taps, and drainage blocks. Water leakage, blocked drain, pipe repair, tap repair.'
    },
    {
        'category': cat_repair,
        'name': 'Fan Repair',
        'description': 'Repair ceiling fans, table fans, and exhaust fans. Fan not working, slow fan, noisy fan, fan motor problems, fan installation.'
    },
    {
        'category': cat_repair,
        'name': 'Washing Machine Repair',
        'description': 'Repair washing machines that are leaking, not spinning, not draining, or making unusual noise.'
    },
    {
        'category': cat_repair,
        'name': 'Refrigerator Repair',
        'description': 'Repair refrigerators and freezers. Fridge not cooling, water leaking, unusual noise, freezer problems.'
    },
    {
        'category': cat_repair,
        'name': 'Electrical Wiring Repair',
        'description': 'Electrical wiring inspection and repair. Power problems, short circuit, wiring faults, electrical issues.'
    },
    {
        'category': cat_repair,
        'name': 'Geyser Repair',
        'description': 'Repair water heaters and geysers. Geyser not heating, water heater problems, heating element repair.'
    },
    {
        'category': cat_repair,
        'name': 'Light and Switch Repair',
        'description': 'Repair lights, switches, sockets, and electrical fittings. Light not working, broken switch, socket repair.'
    },
]

for service_data in services:
    ServiceListing.objects.get_or_create(
        category=service_data['category'],
        name=service_data['name'],
        defaults={'description': service_data['description']}
    )

print("SUCCESS: Service catalog updated!")
