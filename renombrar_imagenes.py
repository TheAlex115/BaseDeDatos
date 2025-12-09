import os

renombres = {
    'NVIDIA RTX 4060 Ti 8GB.jpg': 'nvidia_rtx_4060_ti.jpg',
    'AMD Radeon RX 7600 8GB.png': 'amd_radeon_rx_7600.png',
    'Intel Core i5-13400F.jpg': 'intel_core_i5_13400f.jpg',
    'AMD Ryzen 5 7600X.jpg': 'amd_ryzen_5_7600x.jpg',
    'Corsair Vengeance 16GB DDR4 3200MHz.jpg': 'corsair_vengeance_16gb.jpg',
    'Kingston Fury Beast 32GB DDR5 5600MHz.png': 'kingston_fury_beast_32gb.png',
    'Samsung 970 EVO Plus 1TB NVMe.jpg': 'samsung_970_evo_plus.jpg',
    'WD Black SN850X 2TB NVMe.jpg': 'wd_black_sn850x.jpg',
    'ASUS ROG STRIX B660-F Gaming.jpg': 'asus_rog_strix_b660.jpg',
    'MSI MAG B550 TOMAHAWK.jpg': 'msi_mag_b550_tomahawk.jpg',
    'Corsair RM750e 750W 80+ Gold.jpg': 'corsair_rm750e_750w.jpg',
    'EVGA 600W 80+ Bronze.jpg': 'evga_600w_bronze.jpg',
    'Cooler Master Hyper 212 RGB.png': 'cooler_master_hyper_212.png',
    'NZXT Kraken X63 280mm AIO.jpg': 'nzxt_kraken_x63.jpg',
    'Logitech G502 Hero.png': 'logitech_g502_hero.png',
    'Razer BlackWidow V3 Mechanical.jpg': 'razer_blackwidow_v3.jpg',
}

carpeta = 'static/images/'

for viejo, nuevo in renombres.items():
    ruta_vieja = os.path.join(carpeta, viejo)
    ruta_nueva = os.path.join(carpeta, nuevo)
    
    if os.path.exists(ruta_vieja):
        os.rename(ruta_vieja, ruta_nueva)
        print(f'✓ {viejo} → {nuevo}')
    else:
        print(f'✗ No encontrado: {viejo}')