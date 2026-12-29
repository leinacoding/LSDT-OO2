from django.core.management.base import BaseCommand
from portal.models import Announcement, Category, Project, Service
from portal.attachment_catalog import CATALOG as ATTACHMENT_CATALOG

CATALOG = [
    ('Computer Science', '🔬', ['Computer Scientist', 'Computer Science Researcher', 'Computer Science Lecturer', 'Computer Science Instructor', 'Computer Science Tutor', 'Computational Scientist', 'Research Assistant', 'Research Scientist', 'Algorithm Developer', 'Algorithm Researcher', 'Computing Specialist', 'Computing Consultant']),
    ('Software Development', '💻', ['Custom Software Development', 'Full-Stack Application Development', 'Business Software Development', 'Workflow Management Systems', 'Dashboard Systems']),
    ('Web Development', '🌐', [
        'Front-End Development', 'Front-End Developer', 'Front-End Engineer', 'HTML Developer', 'CSS Developer', 'JavaScript Developer', 'React Developer', 'Angular Developer', 'Vue Developer', 'UI Developer', 'Web Interface Developer',
        'Back-End Development', 'Back-End Developer', 'Back-End Engineer', 'Server-Side Developer', 'API Developer', 'Database Application Developer', 'Node.js Developer', 'Django Developer', 'Flask Developer', 'Laravel Developer', 'ASP.NET Developer',
        'Full-Stack Development', 'Full-Stack Developer', 'Full-Stack Engineer', 'Full-Stack Web Developer', 'Full-Stack Application Developer', 'MERN Developer', 'MEAN Developer', 'LAMP Developer',
        'Website Development', 'Website Developer', 'Website Programmer', 'Website Designer', 'Business Website Developer', 'Corporate Website Developer', 'Personal Website Developer', 'Portfolio Website Developer', 'School Website Developer', 'Hospital Website Developer', 'Government Website Developer', 'NGO Website Developer', 'Church Website Developer', 'Job Portal Developer', 'Booking Website Developer', 'News Website Developer',
        'E-Commerce Development', 'E-Commerce Developer', 'Online Store Developer', 'Shopify Developer', 'WooCommerce Developer', 'Magento Developer', 'E-Commerce Programmer', 'Payment Integration Developer', 'Shopping Cart Developer', 'E-Commerce Administrator',
        'WordPress', 'WordPress Developer', 'WordPress Designer', 'WordPress Administrator', 'WordPress Plugin Developer', 'WordPress Theme Developer', 'WordPress Security Specialist', 'WordPress SEO Specialist', 'WordPress Maintenance Specialist',
    ]),
    ('Python Development', '🐍', ['Python Programming', 'Python Web Development', 'Python API Development', 'Python Automation', 'Data Analysis']),
    ('Django Development', '🎯', ['Django Website Development', 'Django REST Framework', 'Django Authentication', 'Django Dashboard Development', 'Django Deployment']),
    ('JavaScript & TypeScript', '🟨', ['JavaScript Development', 'TypeScript Development', 'Node.js Development', 'Real-Time Applications', 'Interactive Websites']),
    ('Frontend Development', '🎨', ['HTML Development', 'CSS Development', 'Responsive Web Design', 'Dashboard Interfaces', 'Accessibility']),
    ('UI/UX Design', '🖌️', ['UI Design', 'UX Design', 'Wireframe Design', 'Prototype Design', 'Design Systems']),
    ('Mobile App Development', '📱', ['Android Development', 'Flutter Development', 'Mobile UI Development', 'Mobile API Development', 'Push Notifications']),
    ('Database Development', '🗄️', ['Database Design', 'MySQL', 'PostgreSQL', 'Data Modeling', 'Database Optimization']),
    ('Data Science & Analytics', '📊', ['Data Analysis', 'Data Cleaning', 'Data Visualization', 'Business Intelligence', 'Automated Reports']),
    ('Artificial Intelligence', '🤖', ['AI Application Development', 'AI Chatbots', 'Generative AI Applications', 'AI Automation', 'AI Document Processing']),
    ('Machine Learning', '🧠', ['Machine Learning Models', 'Classification', 'Regression', 'Forecasting Models', 'Anomaly Detection']),
    ('Cybersecurity', '🔐', [
        'Ethical Hacking', 'Penetration Testing', 'Network Security', 'Web Security', 'Application Security', 'Mobile Security',
        'Cloud Security', 'Data Security', 'Identity & Access Management', 'Malware Analysis', 'Digital Forensics',
        'Incident Response', 'Threat Intelligence', 'Security Operations', 'Vulnerability Assessment', 'Security Auditing',
        'Red Team', 'Blue Team', 'Purple Team', 'Cryptography', 'Cybercrime Investigation', 'Social Engineering Security',
        'IoT Security', 'Blockchain Security', 'Endpoint Security', 'Email Security', 'Infrastructure Security',
        'Cybersecurity Risk Management', 'Governance, Risk & Compliance', 'Security Architecture', 'Security Engineering',
        'DevSecOps', 'Privacy & Data Protection', 'Security Automation', 'Cybersecurity Training', 'Security Consulting',
        'Security Research', 'Bug Bounty', 'Cybersecurity Software Development', 'Cybersecurity Support & Monitoring',
    ]),
    ('Computer Networking', '🌐', ['Network Design', 'LAN Installation', 'Network Troubleshooting', 'Router Configuration', 'Firewall Configuration']),
    ('Fiber Optic & Internet', '📡', ['Fiber Optic Installation', 'Fiber Optic Splicing', 'FTTH Installation', 'Internet Installation', 'Fiber Maintenance']),
    ('Cloud Computing', '☁️', ['Cloud Architecture', 'Cloud Application Deployment', 'Cloud Storage', 'Cloud Security', 'Cloud Migration']),
    ('DevOps', '⚙️', ['Git', 'GitHub', 'CI/CD', 'Docker', 'Automated Deployment']),
    ('Software Testing & QA', '🧪', ['Manual Testing', 'Automated Testing', 'API Testing', 'Security Testing', 'Performance Testing']),
    ('E-Commerce', '🛒', ['Online Store Development', 'Shopping Cart', 'Checkout Systems', 'Order Management', 'Product Search']),
    ('Computer Science Training', '🎓', ['Python Training', 'Django Training', 'Web Development Training', 'Networking Training', 'Cybersecurity Training']),
    ('IT Consultancy', '🧑‍💼', ['IT Consultancy', 'Software Consultancy', 'Network Consultancy', 'Technology Planning', 'Digital Transformation Consultancy']),
    ('Hardware & Technical Services', '🖥️', ['Computer Repair', 'Laptop Repair', 'Hardware Upgrades', 'Computer Diagnostics', 'Printer Installation']),
    ('Cyber Café Services', '🏪', ['Internet Browsing', 'Document Typing', 'Printing Services', 'Scanning', 'Online Application Assistance']),
    ('Student Money-Making Services', '🎓', ['CV Preparation', 'Report Formatting', 'Data Entry', 'Graphic Design', 'Freelance Services']),
    ('Digital Content Management', '📁', ['Document Management', 'File Management', 'Image Management', 'Content Publishing', 'Digital Asset Management']),
    ('Payment Systems', '💳', ['M-Pesa Integration', 'Payment Verification', 'Billing Systems', 'Invoice Systems', 'Payment Security']),
    ('Ethical Hacking & Penetration Testing', '🛡️', ['Ethical Hacking', 'Penetration Testing', 'Web Application Penetration Testing', 'Vulnerability Scanning', 'Authorized Security Testing']),
    ('Digital Forensics', '🔎', ['Digital Evidence Analysis', 'Digital Investigation', 'File-System Analysis', 'Log Analysis', 'Incident Investigation']),
    ('Wi-Fi & Wireless Networks', '📶', ['Wi-Fi Installation', 'Wi-Fi Configuration', 'Wireless Network Design', 'Wireless Security', 'Wireless Troubleshooting']),
    ('MikroTik & Routing', '📡', ['MikroTik Configuration', 'MikroTik Router Setup', 'MikroTik Firewall', 'Bandwidth Management', 'Remote Router Management']),
    ('Server Administration', '🖥️', ['Linux Server Setup', 'Windows Server Setup', 'VPS Setup', 'Web Server Setup', 'Server Security']),
    ('Linux & System Administration', '🐧', ['Linux Installation', 'Linux Configuration', 'Linux Administration', 'Shell Scripting', 'Linux Troubleshooting']),
    ('Windows & IT Support', '🪟', ['Windows Installation', 'Windows Configuration', 'Active Directory', 'Computer Troubleshooting', 'Technical Support']),
    ('API & System Integration', '🔌', ['REST API Development', 'API Integration', 'Third-Party API Integration', 'M-Pesa API Integration', 'System-to-System Integration']),
    ('Blockchain & Web3', '🔗', ['Blockchain Applications', 'Blockchain APIs', 'Smart Contract Development', 'Web3 Applications', 'Blockchain Training']),
    ('Internet of Things', '📟', ['IoT Applications', 'IoT Sensors', 'IoT Dashboards', 'Device Communication', 'IoT System Development']),
    ('Embedded Systems', '🔌', ['Embedded Programming', 'Microcontroller Programming', 'Arduino Development', 'Raspberry Pi Development', 'Device Integration']),
    ('System Analysis & Design', '🧪', ['Requirements Analysis', 'System Analysis', 'System Design', 'UML Modeling', 'Technical Specifications']),
    ('Research & Technology', '🔬', ['Computer Science Research', 'Software Research', 'IT Research', 'Technology Evaluation', 'Technical Literature Research']),
    ('Computer Science Projects', '🎓', ['Final-Year Computer Science Projects', 'Software Projects', 'Python Projects', 'Django Projects', 'Networking Projects']),
    ('Technical Documentation', '📖', ['Software Documentation', 'API Documentation', 'Database Documentation', 'Installation Guides', 'Technical Reports']),
    ('System Maintenance', '🔄', ['Website Maintenance', 'Software Maintenance', 'Database Maintenance', 'Security Updates', 'Bug Fixing']),
    ('Backup & Data Recovery', '💾', ['Database Backup', 'Website Backup', 'Server Backup', 'Disaster Recovery', 'Data Recovery']),
    ('Digital Security & Access Control', '🔒', ['User Authentication', 'Role-Based Access Control', 'Permission Management', 'Secure Downloads', 'Audit Logs']),
    ('Search & Information Retrieval', '🔎', ['Website Search', 'Database Search', 'Advanced Search', 'Search Filters', 'Information Retrieval Systems']),
    ('Deployment & Hosting', '🚀', ['Website Deployment', 'Django Deployment', 'Python Deployment', 'Cloud Deployment', 'SSL Installation']),
    ('Performance Optimization', '⚡', ['Website Optimization', 'Django Optimization', 'Database Optimization', 'API Optimization', 'Page Speed Optimization']),
    ('Version Control & Collaboration', '🔀', ['Git', 'GitHub', 'GitLab', 'Repository Setup', 'Branch Management']),
    ('Business Information Systems', '🏢', ['Enterprise Resource Planning Systems', 'Customer Relationship Management', 'Human Resource Systems', 'Inventory Systems', 'Business Dashboards']),
    ('Project Management Technology', '📋', ['IT Project Planning', 'Requirements Management', 'Agile Development', 'Scrum', 'Project Tracking']),
    ('Digital Transformation', '🌍', ['Business Digitization', 'Process Digitization', 'Paperless Office Systems', 'Digital Workflows', 'Digital Strategy']),
    ('Computer Graphics & Game Development', '🎮', ['Computer Graphics', '2D Graphics', '3D Graphics', 'Game Development', 'Simulation Applications']),
    ('GIS & Geospatial Technology', '🌍', ['GIS Applications', 'Geographic Data Processing', 'Digital Mapping', 'Location-Based Systems', 'Mapping Applications']),
    ('Education Technology', '🏫', ['School Management Systems', 'Student Information Systems', 'Online Learning Systems', 'Online Examination Systems', 'Digital Classrooms']),
    ('Fintech & Digital Finance', '🏦', ['Payment Systems', 'M-Pesa Systems', 'Digital Wallets', 'Billing Systems', 'Financial Dashboards']),
    ('Digital Marketing Technology', '📢', ['Digital Campaign Systems', 'Email Marketing Systems', 'Customer Engagement Systems', 'Analytics Dashboards', 'Digital Marketing Automation']),
    ('Professional Training', '🧑‍🏫', ['Programming Training', 'Web Development Training', 'Python Training', 'Networking Training', 'Computer Science Training']),
    ('Professional Consultancy', '🧑‍💼', ['IT Consultancy', 'Software Consultancy', 'Web Consultancy', 'Database Consultancy', 'Technology Consultancy']),
    ('Software & System Delivery', '📦', ['Software Installation', 'System Installation', 'Website Delivery', 'Application Delivery', 'System Handover']),
    ('Technical Support & Emergency Services', '🆘', ['Emergency Computer Support', 'Emergency Network Support', 'Website Troubleshooting', 'Server Troubleshooting', 'Remote Technical Support']),
    ('Premium Computer Science Services', '⭐', ['Complete Software Development', 'Complete Website Development', 'Complete Business System', 'Complete AI Solution', 'Enterprise Technology Solution']),
    ('Request a Custom Service', '🆕', ['Request Custom Software', 'Request Website', 'Request Mobile Application', 'Request Cybersecurity Service', 'Other Computer Science Service']),
    ('Computer Hardware & Technical Services', '🖥️', ['Computer Hardware Diagnosis', 'Desktop Computer Assembly', 'Laptop Hardware Diagnosis', 'Computer Repair', 'Hardware Consultancy']),
    ('Laptop Services', '💻', ['Laptop Diagnosis', 'Laptop Repair', 'Laptop Cleaning', 'RAM Upgrade', 'Laptop Screen Replacement']),
    ('Desktop Computer Services', '🖥️', ['Desktop Assembly', 'Desktop Installation', 'Desktop Diagnosis', 'Desktop Repair', 'Desktop Maintenance']),
    ('Computer Components', '🧩', ['CPU / Processor', 'Motherboard', 'RAM / Memory', 'SSD', 'Graphics Card']),
    ('Storage & Data Hardware', '💾', ['HDD Installation', 'SSD Installation', 'Storage Health Diagnosis', 'Disk Cloning', 'RAID Configuration']),
    ('Monitor & Display Services', '🖥️', ['Monitor Installation', 'Monitor Configuration', 'Display Diagnosis', 'Multiple Monitor Setup', 'Display Performance Testing']),
    ('Computer Peripherals', '⌨️', ['Keyboard Installation', 'Mouse Installation', 'Webcam Installation', 'Printer Installation', 'Peripheral Troubleshooting']),
    ('Printer & Scanner Services', '🖨️', ['Printer Installation', 'Printer Configuration', 'Network Printer Setup', 'Scanner Installation', 'Printer Maintenance']),
    ('Computer Cooling Systems', '❄️', ['CPU Cooling Installation', 'Laptop Fan Maintenance', 'Thermal Paste Replacement', 'Overheating Diagnosis', 'Temperature Monitoring']),
    ('Network Hardware', '🌐', ['Router Installation', 'Network Switch Installation', 'Wireless Access Point Installation', 'Firewall Appliance Installation', 'Network Hardware Testing']),
    ('Server Hardware', '🗄️', ['Server Installation', 'Server Assembly', 'Server RAM Upgrade', 'Server Storage Upgrade', 'Server Rack Installation']),
    ('CCTV & Surveillance Hardware', '📹', ['CCTV Camera Installation', 'IP Camera Installation', 'DVR Installation', 'NVR Installation', 'Remote CCTV Access']),
    ('Audio & Video Hardware', '🔊', ['Speaker Installation', 'Microphone Installation', 'Webcam Installation', 'Projector Installation', 'Conference Equipment Setup']),
    ('Streaming Hardware', '🎥', ['Livestream Computer Setup', 'Streaming Camera Setup', 'Capture Card Installation', 'Streaming PC Configuration', 'OBS Hardware Configuration']),
    ('Hardware Diagnostics', '🔧', ['Computer Hardware Testing', 'Laptop Hardware Testing', 'CPU Testing', 'RAM Testing', 'Complete Hardware Health Check']),
    ('Computer Installation', '🛠️', ['New Computer Setup', 'New Laptop Setup', 'Office Computer Setup', 'Computer Lab Setup', 'Complete Workstation Setup']),
    ('Office IT Hardware Setup', '🏢', ['Office Computer Installation', 'Office Network Installation', 'Printer Installation', 'Wi-Fi Installation', 'Complete Office IT Setup']),
    ('Hardware Replacement', '🔩', ['RAM Replacement', 'SSD Replacement', 'Battery Replacement', 'Keyboard Replacement', 'Power Supply Replacement']),
    ('Hardware Maintenance', '🧰', ['Preventive Maintenance', 'Computer Cleaning', 'Laptop Cleaning', 'Hardware Inspection', 'Scheduled Hardware Maintenance']),
    ('Computer Hardware Consultancy', '🛒', ['Computer Buying Advice', 'Laptop Buying Advice', 'Hardware Selection', 'Server Specification', 'IT Hardware Procurement Consultancy']),
    ('IT Infrastructure Hardware', '🏢', ['Server Racks', 'Network Racks', 'Patch Panels', 'Network Switches', 'Complete IT Infrastructure Setup']),
    ('Hardware Upgrade & Modernization', '♻️', ['Old Computer Upgrade', 'Laptop Upgrade', 'Desktop Upgrade', 'RAM Upgrade', 'Computer Performance Improvement']),
    ('Home Computer & Network Setup', '🏠', ['Home Computer Installation', 'Home Wi-Fi Installation', 'Home Network Setup', 'Home Printer Setup', 'Complete Home IT Setup']),
    ('Complete Hardware Solutions', '⭐', ['Complete Computer Setup', 'Complete Office IT Setup', 'Complete Server Setup', 'Complete Wi-Fi Setup', 'Custom Hardware Solution']),
    ('Request Hardware Service', '🆕', ['Request Computer Repair', 'Request Laptop Repair', 'Request Hardware Upgrade', 'Request Network Hardware', 'Other Hardware Service']),
    ('Extra Cyber Café Income Services', '🏪', ['Spiral Binding', 'Phone-to-Computer File Transfer', 'Student Card Design', 'Professional CV Design', 'Digital Catalogue Creation']),
    ('Computer & Cyber Shop Products', '🛒', ['Computer Accessories', 'Flash Disks', 'HDMI Cables', 'Laptop Chargers', 'Networking Products']),
    ('Digital Products', '📦', ['CV Templates', 'Business Templates', 'Invoice Templates', 'Presentation Templates', 'Website Templates']),
]

CYBERSECURITY_JOBS = [
    'Ethical Hacking', 'Penetration Testing', 'Network Security', 'Web Security', 'Application Security', 'Mobile Security',
    'Cloud Security', 'Data Security', 'Identity & Access Management', 'Malware Analysis', 'Digital Forensics',
    'Incident Response', 'Threat Intelligence', 'Security Operations', 'Vulnerability Assessment', 'Security Auditing',
    'Red Team', 'Blue Team', 'Purple Team', 'Cryptography', 'Cybercrime Investigation', 'Social Engineering Security',
    'IoT Security', 'Blockchain Security', 'Endpoint Security', 'Email Security', 'Infrastructure Security',
    'Cybersecurity Risk Management', 'Governance, Risk & Compliance', 'Security Architecture', 'Security Engineering',
    'DevSecOps', 'Privacy & Data Protection', 'Security Automation', 'Cybersecurity Training', 'Security Consulting',
    'Security Research', 'Bug Bounty', 'Cybersecurity Software Development', 'Cybersecurity Support & Monitoring',
]
CATALOG = [
    ('Cybersecurity', '🔐', CYBERSECURITY_JOBS) if name == 'Cybersecurity' else ('UI/UX' if name == 'Ui/Ux' else name, icon, items)
    for name, icon, items in ATTACHMENT_CATALOG
]

class Command(BaseCommand):
    help = 'Seeds the portal with the service catalog and demo content.'

    def handle(self, *args, **options):
        category_names = {name for name, _icon, _items in CATALOG}
        Category.objects.exclude(name__in=category_names).delete()
        Category.objects.filter(name='Website Development').update(name='Web Development')
        for order, (name, icon, items) in enumerate(CATALOG, 1):
            category, _ = Category.objects.update_or_create(name=name, defaults={'icon': icon, 'order': order})
            category.services.exclude(title__in=items).delete()
            for service_order, title in enumerate(items, 1):
                Service.objects.update_or_create(
                    category=category,
                    title=title,
                    defaults={
                        'order': service_order,
                        'subtitle': '',
                        'description': '',
                    },
                )
        project, _ = Project.objects.update_or_create(title='Clinic Operations Dashboard', defaults={'client': 'Health operations', 'summary': 'A secure dashboard for appointments, records and reporting.', 'price': 25000})
        project.services.set(Service.objects.filter(title__in=['Dashboard Systems', 'Django Dashboard Development']))
        project, _ = Project.objects.update_or_create(title='Modern Business Website', defaults={'client': 'LSDT Studio', 'summary': 'A responsive, conversion-ready business web presence.', 'price': 15000})
        project.services.set(Service.objects.filter(title__in=['Business Websites', 'Responsive Web Design']))
        Announcement.objects.update_or_create(title='New service catalog is live', defaults={'body': 'Browse the full technical services list from the left navigation.', 'kind': 'Release'})
        Announcement.objects.update_or_create(title='Protected project delivery', defaults={'body': 'Verified payments unlock files stored outside the public static directory.', 'kind': 'Notice'})
        self.stdout.write(self.style.SUCCESS('Portal catalog seeded successfully.'))
