CREATE DATABASE IF NOT EXISTS hotel_booking_db;
USE hotel_booking_db;

DROP TABLE IF EXISTS notifications, reviews, payments, bookings, gallery_images, room_images, amenities, facilities, offers, rooms, room_types, users, hotel_info;

CREATE TABLE hotel_info (id INT PRIMARY KEY AUTO_INCREMENT,name VARCHAR(150),tagline VARCHAR(255),about TEXT,address TEXT,phone VARCHAR(50),email VARCHAR(120),map_embed_url TEXT,hero_image_url TEXT);
CREATE TABLE users (id INT PRIMARY KEY AUTO_INCREMENT,name VARCHAR(120) NOT NULL,email VARCHAR(150) UNIQUE NOT NULL,phone VARCHAR(30),password_hash VARCHAR(255) NOT NULL,role ENUM('customer','admin') DEFAULT 'customer',created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE room_types (id INT PRIMARY KEY AUTO_INCREMENT,name VARCHAR(100) UNIQUE NOT NULL,price DECIMAL(10,2) NOT NULL,capacity INT NOT NULL,bed_type VARCHAR(100),description TEXT,featured TINYINT DEFAULT 0,active TINYINT DEFAULT 1);
CREATE TABLE rooms (id INT PRIMARY KEY AUTO_INCREMENT,room_type_id INT NOT NULL,room_number VARCHAR(20) UNIQUE NOT NULL,status ENUM('Available','Occupied','Maintenance') DEFAULT 'Available',FOREIGN KEY(room_type_id) REFERENCES room_types(id));
CREATE TABLE room_images (id INT PRIMARY KEY AUTO_INCREMENT,room_type_id INT NOT NULL,title VARCHAR(150),image_url TEXT NOT NULL,sort_order INT DEFAULT 0,FOREIGN KEY(room_type_id) REFERENCES room_types(id) ON DELETE CASCADE);
CREATE TABLE amenities (id INT PRIMARY KEY AUTO_INCREMENT,room_type_id INT NOT NULL,name VARCHAR(100) NOT NULL,FOREIGN KEY(room_type_id) REFERENCES room_types(id) ON DELETE CASCADE);
CREATE TABLE facilities (id INT PRIMARY KEY AUTO_INCREMENT,name VARCHAR(100),description VARCHAR(255),icon VARCHAR(50),sort_order INT DEFAULT 0,active TINYINT DEFAULT 1);
CREATE TABLE gallery_images (id INT PRIMARY KEY AUTO_INCREMENT,category VARCHAR(100),title VARCHAR(150),image_url TEXT,featured TINYINT DEFAULT 0,active TINYINT DEFAULT 1);
CREATE TABLE offers (id INT PRIMARY KEY AUTO_INCREMENT,title VARCHAR(150),description TEXT,code VARCHAR(50) UNIQUE,discount_percent DECIMAL(5,2),start_date DATE,end_date DATE,active TINYINT DEFAULT 1);
CREATE TABLE bookings (id INT PRIMARY KEY AUTO_INCREMENT,user_id INT NOT NULL,room_id INT NOT NULL,check_in DATE NOT NULL,check_out DATE NOT NULL,guests INT NOT NULL,subtotal DECIMAL(10,2) NOT NULL,discount DECIMAL(10,2) DEFAULT 0,total_amount DECIMAL(10,2) NOT NULL,
advance_amount DECIMAL(10,2) NOT NULL DEFAULT 0,
balance_amount DECIMAL(10,2) NOT NULL DEFAULT 0,
advance_paid DECIMAL(10,2) NOT NULL DEFAULT 0,
balance_paid DECIMAL(10,2) NOT NULL DEFAULT 0,
cancellation_fee DECIMAL(10,2) NOT NULL DEFAULT 0,
refund_amount DECIMAL(10,2) NOT NULL DEFAULT 0,
status ENUM('Pending','Confirmed','Checked-in','Checked-out','Cancelled','Rejected') DEFAULT 'Pending',created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,cancelled_at DATETIME NULL,FOREIGN KEY(user_id) REFERENCES users(id),FOREIGN KEY(room_id) REFERENCES rooms(id));
CREATE TABLE payments (id INT PRIMARY KEY AUTO_INCREMENT,booking_id INT NOT NULL,method VARCHAR(50),gateway VARCHAR(50),status ENUM('Pending','Paid','Failed','Refunded') DEFAULT 'Pending',amount DECIMAL(10,2) NOT NULL,razorpay_order_id VARCHAR(100),razorpay_payment_id VARCHAR(100),razorpay_signature VARCHAR(255),paid_at DATETIME NULL,balance_paid_at DATETIME NULL,created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,FOREIGN KEY(booking_id) REFERENCES bookings(id) ON DELETE CASCADE);
CREATE TABLE notifications (
 id INT PRIMARY KEY AUTO_INCREMENT,
 user_id INT NOT NULL,
 booking_id INT NULL,
 type VARCHAR(50) NOT NULL,
 title VARCHAR(180) NOT NULL,
 message TEXT NOT NULL,
 read_at DATETIME NULL,
 created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
 FOREIGN KEY(booking_id) REFERENCES bookings(id) ON DELETE SET NULL
);

CREATE TABLE reviews (id INT PRIMARY KEY AUTO_INCREMENT,booking_id INT UNIQUE NOT NULL,user_id INT NOT NULL,rating INT NOT NULL CHECK(rating BETWEEN 1 AND 5),review TEXT NOT NULL,visible TINYINT DEFAULT 1,created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,FOREIGN KEY(booking_id) REFERENCES bookings(id) ON DELETE CASCADE,FOREIGN KEY(user_id) REFERENCES users(id));

INSERT INTO hotel_info(name,tagline,about,address,phone,email,map_embed_url,hero_image_url) VALUES('Grand Horizon Hotel','Comfort. Luxury. Memorable Stays.','A welcoming city hotel offering comfortable rooms, modern facilities, warm hospitality and convenient access to local attractions.','Pune, Maharashtra, India','+91 90000 00000','info@grandhorizonhotel.com','https://www.google.com/maps?q=Pune%2C%20Maharashtra&output=embed','https://images.unsplash.com/photo-1566073771259-6a8506099945?auto=format&fit=crop&w=1800&q=85');

INSERT INTO users(name,email,phone,password_hash,role) VALUES('Administrator','admin@hotel.local','9999999999','pbkdf2:sha256:600000$hoteladmin$dc935fb86480c3361986e06ddb829901aa952ae83451002667efb2af5081c445','admin');
INSERT INTO room_types(name,price,capacity,bed_type,description,featured) VALUES
('Deluxe Room',3500,2,'King Bed','Elegant room for couples or solo guests with a comfortable king bed and modern amenities.',1),
('Super Deluxe Room',4500,3,'King Bed + Sofa Bed','Spacious upgraded room with extra seating and generous guest capacity.',1),
('Premium Room',5500,3,'King Bed','Premium room with refined interiors, extra space and enhanced comfort.',1),
('Family Room',6500,4,'2 Queen Beds','Large family-friendly room designed for comfortable stays with up to four guests.',1),
('Suite',8500,4,'King Bed + Sofa Bed','Large suite with separate sitting area and a premium stay experience.',1);
INSERT INTO rooms(room_type_id,room_number) VALUES(1,'101'),(1,'102'),(1,'103'),(2,'201'),(2,'202'),(3,'301'),(3,'302'),(4,'401'),(4,'402'),(5,'501'),(5,'502');
INSERT INTO facilities(name,description,icon,sort_order) VALUES
('Free Wi-Fi','High-speed Wi-Fi throughout the hotel','wifi',1),('Swimming Pool','Clean and relaxing swimming pool','pool',2),('Gym','Modern fitness area for guests','gym',3),('Restaurant','On-site dining with multi-cuisine options','restaurant',4),('Parking','Convenient on-site parking','parking',5),('24×7 Reception','Front desk support throughout the day','desk',6),('Room Service','Convenient in-room service','service',7),('Airport/City Transfer','Transfer assistance on request','car',8);
INSERT INTO offers(title,description,code,discount_percent,start_date,end_date) VALUES('Weekend Escape','Save on selected weekend stays.','WEEKEND10',10,CURDATE(),DATE_ADD(CURDATE(),INTERVAL 365 DAY)),('Family Holiday','Special discount for family stays.','FAMILY15',15,CURDATE(),DATE_ADD(CURDATE(),INTERVAL 365 DAY));
INSERT INTO amenities(room_type_id,name) VALUES(1,'Air Conditioning'),(1,'Free Wi-Fi'),(1,'TV'),(1,'Attached Bathroom'),(1,'Tea/Coffee Maker'),(2,'Air Conditioning'),(2,'Free Wi-Fi'),(2,'Smart TV'),(2,'Mini Fridge'),(2,'Sofa Seating'),(3,'Air Conditioning'),(3,'Free Wi-Fi'),(3,'Smart TV'),(3,'Work Desk'),(3,'Mini Fridge'),(4,'Air Conditioning'),(4,'Free Wi-Fi'),(4,'2 Beds'),(4,'Dining Space'),(4,'Mini Fridge'),(5,'Living Area'),(5,'King Bed'),(5,'Smart TV'),(5,'Mini Fridge'),(5,'Premium Bathroom');
INSERT INTO room_images(room_type_id,title,image_url,sort_order) SELECT id,name,CASE id WHEN 1 THEN 'https://images.unsplash.com/photo-1611892440504-42a792e24d32?auto=format&fit=crop&w=1000&q=80' WHEN 2 THEN 'https://images.unsplash.com/photo-1590490360182-c33d57733427?auto=format&fit=crop&w=1000&q=80' WHEN 3 THEN 'https://images.unsplash.com/photo-1566665797739-1674de7a421a?auto=format&fit=crop&w=1000&q=80' WHEN 4 THEN 'https://images.unsplash.com/photo-1595576508898-0ad5c879a061?auto=format&fit=crop&w=1000&q=80' ELSE 'https://images.unsplash.com/photo-1582719478250-c89cae4dc85b?auto=format&fit=crop&w=1000&q=80' END,1 FROM room_types;
INSERT INTO gallery_images(category,title,image_url,featured) VALUES
('Hotel','Hotel Exterior','https://images.unsplash.com/photo-1566073771259-6a8506099945?auto=format&fit=crop&w=1200&q=80',1),
('Exterior','Hotel Exterior View','https://images.unsplash.com/photo-1551882547-ff40c63fe5fa?auto=format&fit=crop&w=1200&q=80',1),
('Reception','Reception','https://images.unsplash.com/photo-1564501049412-61c2a3083791?auto=format&fit=crop&w=1200&q=80',1),
('Lobby','Lobby','https://images.unsplash.com/photo-1600607687920-4e2a09cf159d?auto=format&fit=crop&w=1200&q=80',1),
('Restaurant','Restaurant','https://images.unsplash.com/photo-1517248135467-4c7edcad34c4?auto=format&fit=crop&w=1200&q=80',1),
('Swimming Pool','Swimming Pool','https://images.unsplash.com/photo-1576013551627-0cc20b96c2a7?auto=format&fit=crop&w=1200&q=80',1),
('Gym','Gym','https://images.unsplash.com/photo-1534438327276-14e5300c3a48?auto=format&fit=crop&w=1200&q=80',1),
('Parking','Parking','https://images.unsplash.com/photo-1506521781263-d8422e82f27a?auto=format&fit=crop&w=1200&q=80',1),
('Deluxe','Deluxe Room','https://images.unsplash.com/photo-1611892440504-42a792e24d32?auto=format&fit=crop&w=1200&q=80',1),
('Premium','Premium Room','https://images.unsplash.com/photo-1566665797739-1674de7a421a?auto=format&fit=crop&w=1200&q=80',1),
('Family','Family Room','https://images.unsplash.com/photo-1595576508898-0ad5c879a061?auto=format&fit=crop&w=1200&q=80',1),
('Suite','Suite','https://images.unsplash.com/photo-1582719478250-c89cae4dc85b?auto=format&fit=crop&w=1200&q=80',1);
