"""Fictional provider profiles for the ten local seed accounts."""

PROFILES = {
    'provider1': (
        'Deep House Cleaning', 'Home Cleaning Specialist', 5,
        'I clean occupied homes around New Baneshwor. I start with the kitchen and bathrooms, then work through the rooms you want me to prioritize.',
        'Kitchen degreasing, bathroom descaling, floor care',
    ),
    'provider2': (
        'Sofa Steam Wash', 'Upholstery Cleaning Technician', 6,
        'I clean fabric sofas and dining chairs in Koteshwor. Before treating a stain, I check the care label and test a hidden patch of fabric.',
        'Fabric assessment, spot treatment, steam extraction',
    ),
    'provider3': (
        'Deep House Cleaning', 'Move-in Cleaning Specialist', 7,
        'Most of my work is preparing flats for new tenants in Boudha. I focus on empty cupboards, window tracks and corners that are hard to reach once furniture arrives.',
        'Move-in cleaning, cabinet interiors, window tracks',
    ),
    'provider4': (
        'Sofa Steam Wash', 'Furniture Care Specialist', 8,
        'I work on sectional sofas, armchairs and removable cushions around Maharajgunj. Tell me about old stains or previous treatments so I can plan the cleaning.',
        'Sectional sofas, cushion cleaning, fabric-safe stain treatment',
    ),
    'provider5': (
        'Deep House Cleaning', 'Residential Deep Cleaner', 4,
        'I help households in Kalanki catch up on deep cleaning. I can concentrate on a single room or plan a full clean around your household routine.',
        'Dust removal, tile and grout cleaning, balcony cleaning',
    ),
    'provider6': (
        'Air Conditioning Repair', 'AC Service Technician', 10,
        'I diagnose split AC units that leak, make unusual noises or struggle to cool a room. I explain the fault and discuss parts costs before starting repairs.',
        'Split AC diagnostics, condensate drainage, airflow checks',
    ),
    'provider7': (
        'Electrical Wiring Repair', 'Residential Electrician', 8,
        'I trace wiring faults in homes and small offices around Jawalakhel. I check the affected circuit and explain which fittings or wiring need attention.',
        'Circuit fault tracing, switch replacement, socket repairs',
    ),
    'provider8': (
        'Emergency Plumbing', 'Plumbing Repair Technician', 6,
        'I handle leaking joints, broken taps and blocked drains around Thimi. For urgent requests I confirm my earliest arrival time before you accept the quote.',
        'Leak tracing, pipe joints, tap and drain repairs',
    ),
    'provider9': (
        'Fan Repair', 'Fan Repair Specialist', 5,
        'I repair ceiling, pedestal and exhaust fans in Kirtipur. I check for mechanical wear and electrical faults when a fan slows down, rattles or stops starting.',
        'Bearing replacement, capacitor testing, fan balancing',
    ),
    'provider10': (
        'Geyser Repair', 'Water Heater Technician', 7,
        'I inspect electric geysers that heat slowly, cut out or leak. I check the thermostat, element and seals and discuss repair options before replacing parts.',
        'Electric geyser diagnostics, thermostat checks, element replacement',
    ),
}


def profile_fields(account, service):
    expected, title, radius, bio, skills = PROFILES[account['username']]
    area = f"{account['area']}, {account['city']}"
    if expected != service:
        # Catalogues with fewer services can assign a different trade.
        title = f'{service} Specialist'
        bio = f'I offer {service.lower()} around {area}. I confirm the scope and cost before each visit.'
        skills = service
    return dict(
        professional_title=title, service_radius_km=radius,
        service_area=area, bio=bio, skills=skills,
    )
