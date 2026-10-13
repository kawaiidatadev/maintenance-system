-- MySQL dump 10.13  Distrib 8.0.46, for Linux (x86_64)
--
-- Host: localhost    Database: maintenance_db
-- ------------------------------------------------------
-- Server version	8.0.46

/*!40101 SET @OLD_CHARACTER_SET_CLIENT=@@CHARACTER_SET_CLIENT */;
/*!40101 SET @OLD_CHARACTER_SET_RESULTS=@@CHARACTER_SET_RESULTS */;
/*!40101 SET @OLD_COLLATION_CONNECTION=@@COLLATION_CONNECTION */;
/*!50503 SET NAMES utf8mb4 */;
/*!40103 SET @OLD_TIME_ZONE=@@TIME_ZONE */;
/*!40103 SET TIME_ZONE='+00:00' */;
/*!40014 SET @OLD_UNIQUE_CHECKS=@@UNIQUE_CHECKS, UNIQUE_CHECKS=0 */;
/*!40014 SET @OLD_FOREIGN_KEY_CHECKS=@@FOREIGN_KEY_CHECKS, FOREIGN_KEY_CHECKS=0 */;
/*!40101 SET @OLD_SQL_MODE=@@SQL_MODE, SQL_MODE='NO_AUTO_VALUE_ON_ZERO' */;
/*!40111 SET @OLD_SQL_NOTES=@@SQL_NOTES, SQL_NOTES=0 */;

--
-- Current Database: `maintenance_db`
--

CREATE DATABASE /*!32312 IF NOT EXISTS*/ `maintenance_db` /*!40100 DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci */ /*!80016 DEFAULT ENCRYPTION='N' */;

USE `maintenance_db`;

--
-- Table structure for table `activation_codes`
--

DROP TABLE IF EXISTS `activation_codes`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `activation_codes` (
  `id` int NOT NULL AUTO_INCREMENT,
  `code` varchar(50) NOT NULL,
  `is_used` tinyint(1) DEFAULT NULL,
  `used_by_user_id` int DEFAULT NULL,
  `used_at` datetime DEFAULT NULL,
  `created_at` datetime DEFAULT NULL,
  `expires_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `code` (`code`),
  KEY `used_by_user_id` (`used_by_user_id`),
  CONSTRAINT `activation_codes_ibfk_1` FOREIGN KEY (`used_by_user_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `activation_codes`
--

LOCK TABLES `activation_codes` WRITE;
/*!40000 ALTER TABLE `activation_codes` DISABLE KEYS */;
INSERT INTO `activation_codes` VALUES (1,'Lc6ay8IThl4',1,1,'2026-07-14 16:26:46','2026-07-14 16:26:30','2026-08-13 16:26:30');
/*!40000 ALTER TABLE `activation_codes` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `activity_spare_parts`
--

DROP TABLE IF EXISTS `activity_spare_parts`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `activity_spare_parts` (
  `id` int NOT NULL AUTO_INCREMENT,
  `preventive_activity_id` int DEFAULT NULL,
  `spare_part_id` int DEFAULT NULL,
  `quantity_required` int DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `preventive_activity_id` (`preventive_activity_id`),
  KEY `spare_part_id` (`spare_part_id`),
  CONSTRAINT `activity_spare_parts_ibfk_1` FOREIGN KEY (`preventive_activity_id`) REFERENCES `preventive_activities` (`id`),
  CONSTRAINT `activity_spare_parts_ibfk_2` FOREIGN KEY (`spare_part_id`) REFERENCES `spare_parts` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `activity_spare_parts`
--

LOCK TABLES `activity_spare_parts` WRITE;
/*!40000 ALTER TABLE `activity_spare_parts` DISABLE KEYS */;
/*!40000 ALTER TABLE `activity_spare_parts` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `area_responsibles`
--

DROP TABLE IF EXISTS `area_responsibles`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `area_responsibles` (
  `id` int NOT NULL AUTO_INCREMENT,
  `area_id` int NOT NULL,
  `user_id` int NOT NULL,
  `position` enum('line_leader','supervisor','manager') NOT NULL,
  `is_active` tinyint(1) DEFAULT NULL,
  `created_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `unique_area_position` (`area_id`,`user_id`,`position`),
  KEY `user_id` (`user_id`),
  CONSTRAINT `area_responsibles_ibfk_1` FOREIGN KEY (`area_id`) REFERENCES `areas` (`id`) ON DELETE CASCADE,
  CONSTRAINT `area_responsibles_ibfk_2` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `area_responsibles`
--

LOCK TABLES `area_responsibles` WRITE;
/*!40000 ALTER TABLE `area_responsibles` DISABLE KEYS */;
/*!40000 ALTER TABLE `area_responsibles` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `areas`
--

DROP TABLE IF EXISTS `areas`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `areas` (
  `id` int NOT NULL AUTO_INCREMENT,
  `name` varchar(100) NOT NULL,
  `parent_id` int DEFAULT NULL,
  `description` text,
  `is_active` tinyint(1) DEFAULT NULL,
  `created_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `parent_id` (`parent_id`),
  CONSTRAINT `areas_ibfk_1` FOREIGN KEY (`parent_id`) REFERENCES `areas` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB AUTO_INCREMENT=9 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `areas`
--

LOCK TABLES `areas` WRITE;
/*!40000 ALTER TABLE `areas` DISABLE KEYS */;
INSERT INTO `areas` VALUES (1,'Produccion',NULL,NULL,1,'2026-07-14 14:20:39'),(2,'Pruebas',1,NULL,1,'2026-07-14 14:20:39'),(3,'Arneses',1,NULL,1,'2026-07-14 14:20:39'),(4,'Tarjetas y ensambles',1,NULL,1,'2026-07-14 14:20:39'),(5,'SMT',1,NULL,1,'2026-07-14 14:20:39'),(6,'Ensambles mecanicos',1,NULL,1,'2026-07-14 14:20:39'),(7,'Almacen',1,NULL,1,'2026-07-14 14:20:39'),(8,'Mantenimiento',1,NULL,1,'2026-07-14 14:20:39');
/*!40000 ALTER TABLE `areas` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `attachment_history`
--

DROP TABLE IF EXISTS `attachment_history`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `attachment_history` (
  `id` int NOT NULL AUTO_INCREMENT,
  `attachment_id` int NOT NULL,
  `action` varchar(20) NOT NULL,
  `user_id` int NOT NULL,
  `created_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `attachment_id` (`attachment_id`),
  KEY `user_id` (`user_id`),
  CONSTRAINT `attachment_history_ibfk_1` FOREIGN KEY (`attachment_id`) REFERENCES `minute_attachments` (`id`),
  CONSTRAINT `attachment_history_ibfk_2` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `attachment_history`
--

LOCK TABLES `attachment_history` WRITE;
/*!40000 ALTER TABLE `attachment_history` DISABLE KEYS */;
/*!40000 ALTER TABLE `attachment_history` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `attachments`
--

DROP TABLE IF EXISTS `attachments`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `attachments` (
  `id` int NOT NULL AUTO_INCREMENT,
  `work_order_id` int NOT NULL,
  `filename` varchar(200) NOT NULL,
  `original_filename` varchar(200) NOT NULL,
  `file_path` varchar(500) NOT NULL,
  `file_size` int DEFAULT NULL,
  `file_type` varchar(50) DEFAULT NULL,
  `description` varchar(200) DEFAULT NULL,
  `uploaded_by_id` int DEFAULT NULL,
  `uploaded_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `work_order_id` (`work_order_id`),
  KEY `uploaded_by_id` (`uploaded_by_id`),
  CONSTRAINT `attachments_ibfk_1` FOREIGN KEY (`work_order_id`) REFERENCES `work_orders` (`id`),
  CONSTRAINT `attachments_ibfk_2` FOREIGN KEY (`uploaded_by_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `attachments`
--

LOCK TABLES `attachments` WRITE;
/*!40000 ALTER TABLE `attachments` DISABLE KEYS */;
/*!40000 ALTER TABLE `attachments` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `autonomous_activities`
--

DROP TABLE IF EXISTS `autonomous_activities`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `autonomous_activities` (
  `id` int NOT NULL AUTO_INCREMENT,
  `equipment_id` int NOT NULL,
  `name` varchar(200) NOT NULL,
  `description` text,
  `instructions` text,
  `frequency_type` enum('daily','weekly','monthly') DEFAULT NULL,
  `frequency_value` int DEFAULT NULL,
  `is_active` tinyint(1) DEFAULT NULL,
  `created_at` datetime DEFAULT NULL,
  `updated_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `equipment_id` (`equipment_id`),
  CONSTRAINT `autonomous_activities_ibfk_1` FOREIGN KEY (`equipment_id`) REFERENCES `equipment` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `autonomous_activities`
--

LOCK TABLES `autonomous_activities` WRITE;
/*!40000 ALTER TABLE `autonomous_activities` DISABLE KEYS */;
/*!40000 ALTER TABLE `autonomous_activities` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `autonomous_executions`
--

DROP TABLE IF EXISTS `autonomous_executions`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `autonomous_executions` (
  `id` int NOT NULL AUTO_INCREMENT,
  `activity_id` int NOT NULL,
  `executed_date` date NOT NULL,
  `responsible_id` int NOT NULL,
  `verified_by_id` int NOT NULL,
  `compliance` tinyint(1) DEFAULT NULL,
  `comments` text,
  `work_order_id` int DEFAULT NULL,
  `created_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `activity_id` (`activity_id`),
  KEY `responsible_id` (`responsible_id`),
  KEY `verified_by_id` (`verified_by_id`),
  KEY `work_order_id` (`work_order_id`),
  CONSTRAINT `autonomous_executions_ibfk_1` FOREIGN KEY (`activity_id`) REFERENCES `autonomous_activities` (`id`),
  CONSTRAINT `autonomous_executions_ibfk_2` FOREIGN KEY (`responsible_id`) REFERENCES `users` (`id`),
  CONSTRAINT `autonomous_executions_ibfk_3` FOREIGN KEY (`verified_by_id`) REFERENCES `users` (`id`),
  CONSTRAINT `autonomous_executions_ibfk_4` FOREIGN KEY (`work_order_id`) REFERENCES `work_orders` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `autonomous_executions`
--

LOCK TABLES `autonomous_executions` WRITE;
/*!40000 ALTER TABLE `autonomous_executions` DISABLE KEYS */;
/*!40000 ALTER TABLE `autonomous_executions` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `currencies`
--

DROP TABLE IF EXISTS `currencies`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `currencies` (
  `id` int NOT NULL AUTO_INCREMENT,
  `code` varchar(3) NOT NULL,
  `name` varchar(50) NOT NULL,
  `symbol` varchar(5) NOT NULL,
  `decimal_places` smallint DEFAULT NULL,
  `decimal_separator` varchar(1) DEFAULT NULL,
  `thousands_separator` varchar(1) DEFAULT NULL,
  `is_active` tinyint(1) DEFAULT NULL,
  `created_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `code` (`code`)
) ENGINE=InnoDB AUTO_INCREMENT=8 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `currencies`
--

LOCK TABLES `currencies` WRITE;
/*!40000 ALTER TABLE `currencies` DISABLE KEYS */;
INSERT INTO `currencies` VALUES (1,'MXN','Peso Mexicano','$',2,'.',',',1,'2026-07-14 14:20:38'),(2,'USD','Dolar Estadounidense','US$',2,'.',',',1,'2026-07-14 14:20:38'),(3,'EUR','Euro','Ôé¼',2,'.',',',1,'2026-07-14 14:20:38'),(4,'BTC','Bitcoin','Ôé┐',8,'.',' ',0,'2026-07-14 14:20:38'),(5,'JPY','Yen Japones','┬Ñ',0,'.',',',0,'2026-07-14 14:20:38'),(6,'GBP','Libra Esterlina','┬ú',2,'.',',',0,'2026-07-14 14:20:38'),(7,'CAD','Dolar Canadiense','C$',2,'.',',',0,'2026-07-14 14:20:38');
/*!40000 ALTER TABLE `currencies` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `custom_alert_recipients`
--

DROP TABLE IF EXISTS `custom_alert_recipients`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `custom_alert_recipients` (
  `id` int NOT NULL AUTO_INCREMENT,
  `alert_id` int NOT NULL,
  `user_id` int NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_alert_recipient` (`alert_id`,`user_id`),
  KEY `user_id` (`user_id`),
  CONSTRAINT `custom_alert_recipients_ibfk_1` FOREIGN KEY (`alert_id`) REFERENCES `custom_alerts` (`id`),
  CONSTRAINT `custom_alert_recipients_ibfk_2` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `custom_alert_recipients`
--

LOCK TABLES `custom_alert_recipients` WRITE;
/*!40000 ALTER TABLE `custom_alert_recipients` DISABLE KEYS */;
/*!40000 ALTER TABLE `custom_alert_recipients` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `custom_alerts`
--

DROP TABLE IF EXISTS `custom_alerts`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `custom_alerts` (
  `id` int NOT NULL AUTO_INCREMENT,
  `name` varchar(100) NOT NULL,
  `description` text,
  `period_type` enum('daily','weekly','monthly','custom') NOT NULL,
  `period_days` int DEFAULT NULL,
  `review_frequency_unit` enum('minutes','hours','days','weeks') NOT NULL,
  `review_frequency_value` int NOT NULL,
  `threshold` int NOT NULL,
  `comparison` enum('>=','>','=','<=') NOT NULL,
  `condition_type` enum('count','time') NOT NULL,
  `time_threshold` float DEFAULT NULL,
  `time_comparison` enum('>=','>','=','<=') DEFAULT NULL,
  `time_period_type` enum('daily','weekly','monthly','custom') DEFAULT NULL,
  `time_period_days` int DEFAULT NULL,
  `scope_type` enum('global','area') NOT NULL,
  `scope_id` int DEFAULT NULL,
  `is_active` tinyint(1) DEFAULT NULL,
  `last_notification_at` datetime DEFAULT NULL,
  `last_evaluated_at` datetime DEFAULT NULL,
  `last_check_status` enum('pending','success','failure') NOT NULL,
  `last_check_message` varchar(255) DEFAULT NULL,
  `created_at` datetime DEFAULT NULL,
  `updated_at` datetime DEFAULT NULL,
  `created_by_id` int DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `created_by_id` (`created_by_id`),
  CONSTRAINT `custom_alerts_ibfk_1` FOREIGN KEY (`created_by_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `custom_alerts`
--

LOCK TABLES `custom_alerts` WRITE;
/*!40000 ALTER TABLE `custom_alerts` DISABLE KEYS */;
/*!40000 ALTER TABLE `custom_alerts` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `equipment`
--

DROP TABLE IF EXISTS `equipment`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `equipment` (
  `id` int NOT NULL AUTO_INCREMENT,
  `system_id` int DEFAULT NULL,
  `code` varchar(50) NOT NULL,
  `name` varchar(100) NOT NULL,
  `category` varchar(50) DEFAULT NULL,
  `location` varchar(100) DEFAULT NULL,
  `plant_section` varchar(50) DEFAULT NULL,
  `manufacturer` varchar(100) DEFAULT NULL,
  `model` varchar(100) DEFAULT NULL,
  `serial_number` varchar(100) DEFAULT NULL,
  `installation_date` date DEFAULT NULL,
  `estimated_life_hours` float DEFAULT NULL,
  `commissioning_date` date DEFAULT NULL,
  `recommended_specialty` varchar(50) DEFAULT NULL,
  `life_remaining_hours` float DEFAULT NULL,
  `last_maintenance_date` date DEFAULT NULL,
  `total_operating_hours` float DEFAULT NULL,
  `photo_filename` varchar(200) DEFAULT NULL,
  `status` varchar(20) DEFAULT NULL,
  `description` text,
  `safety_score` int DEFAULT NULL,
  `production_score` int DEFAULT NULL,
  `quality_score` int DEFAULT NULL,
  `maintenance_score` int DEFAULT NULL,
  `criticality` varchar(1) DEFAULT NULL,
  `last_criticality_review` date DEFAULT NULL,
  `equipment_cost` decimal(20,2) DEFAULT NULL COMMENT 'Costo del equipo antes de IVA/impuestos',
  `downtime_cost` decimal(20,2) DEFAULT NULL COMMENT 'Valor de parada por hora',
  `repair_cost` decimal(20,2) DEFAULT NULL COMMENT 'Calculado: 50% del equipment_cost',
  `downtime_cost_level` varchar(10) DEFAULT NULL,
  `repair_cost_level` varchar(10) DEFAULT NULL,
  `availability_level` varchar(50) DEFAULT NULL,
  `maintenance_model` varchar(30) DEFAULT NULL,
  `model_justification` text,
  `has_legal_maintenance` tinyint(1) DEFAULT NULL,
  `legal_requirements` text,
  `has_subcontracted` tinyint(1) DEFAULT NULL,
  `subcontract_details` text,
  `created_at` datetime DEFAULT NULL,
  `updated_at` datetime DEFAULT NULL,
  `operating_time_method` varchar(30) DEFAULT NULL,
  `daily_operating_hours` float DEFAULT NULL,
  `operating_days_per_week` int DEFAULT NULL,
  `initial_counter_value` float DEFAULT NULL,
  `last_counter_value` float DEFAULT NULL,
  `last_counter_reading_date` date DEFAULT NULL,
  `currency_code` varchar(3) DEFAULT NULL COMMENT 'Moneda original del monto (ISO 4217)',
  PRIMARY KEY (`id`),
  UNIQUE KEY `code` (`code`),
  KEY `system_id` (`system_id`),
  KEY `currency_code` (`currency_code`),
  CONSTRAINT `equipment_ibfk_1` FOREIGN KEY (`system_id`) REFERENCES `systems` (`id`),
  CONSTRAINT `equipment_ibfk_2` FOREIGN KEY (`currency_code`) REFERENCES `currencies` (`code`) ON DELETE SET NULL
) ENGINE=InnoDB AUTO_INCREMENT=28 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `equipment`
--

LOCK TABLES `equipment` WRITE;
/*!40000 ALTER TABLE `equipment` DISABLE KEYS */;
INSERT INTO `equipment` VALUES (1,1,'PRODIMCOM0','Compresor de aire principal','Compresor','Producci├│n','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,50000,'2002-08-10','Electromec├ínico',6305,NULL,43695,NULL,'Operativo','Compresor rojo evans',NULL,NULL,NULL,NULL,NULL,NULL,56764.00,1000.00,28382.00,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 15:59:35','2026-07-14 16:42:30','manual_fixed',7,5,NULL,NULL,NULL,'MXN'),(2,1,'PRODIMCOM1','Compresor de aire secundario','Compresor','Producci├│n','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Operativo','Compresor auxiliar de aire comprimido',NULL,NULL,NULL,NULL,NULL,NULL,56764.00,1000.00,28382.00,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 16:00:53','2026-07-14 16:42:49',NULL,NULL,NULL,NULL,NULL,NULL,'MXN'),(3,1,'PRODIMSEC2','Secadora de aire','Secadora','Producci├│n','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Operativo','Secadora de aire',NULL,NULL,NULL,NULL,NULL,NULL,25000.00,1000.00,12500.00,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 16:01:45','2026-07-14 16:43:12',NULL,NULL,NULL,NULL,NULL,NULL,'MXN'),(4,NULL,'PROARNDES3','Desforradora de cable','Desforradora','Linea de arneses','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Operativo','Desborradora de cable',NULL,NULL,NULL,NULL,NULL,NULL,20000.00,300.00,10000.00,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 16:03:37','2026-07-14 16:43:28',NULL,NULL,NULL,NULL,NULL,NULL,'MXN'),(5,NULL,'PROEMBCOR4','Cortadora de disco','Cortadora','Linea de ensambles mecanicos','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Operativo','Cortadora de disco',NULL,NULL,NULL,NULL,NULL,NULL,5000.00,50.00,2500.00,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 16:04:54','2026-07-14 16:43:41',NULL,NULL,NULL,NULL,NULL,NULL,'MXN'),(6,NULL,'PROPRUPIS5','Estacion de aire caliente','Pistola de aire caliente','Linea de pruebas','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Operativo','Estacion de aire caliente',NULL,NULL,NULL,NULL,NULL,NULL,16000.00,100.00,8000.00,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 16:06:22','2026-07-14 16:44:12',NULL,NULL,NULL,NULL,NULL,NULL,'MXN'),(7,NULL,'PROPRUEST6','Estacion multifuncional','Estaci├│n Multifuncional','Linea de pruebas','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Operativo','La estaci├│n multinacional contiene pistola de aire caliente, sistema de soplete de aire, extractor y herramientas de soldar.',NULL,NULL,NULL,NULL,NULL,NULL,46000.00,100.00,23000.00,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 16:08:21','2026-07-14 16:44:35',NULL,NULL,NULL,NULL,NULL,NULL,'MXN'),(8,NULL,'PROPRUEXT7','Extractor de humo','Extractor de humo','Linea de pruebas','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Operativo','Extractor de humo',NULL,NULL,NULL,NULL,NULL,NULL,15000.00,50.00,7500.00,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 16:09:09','2026-07-14 16:46:25',NULL,NULL,NULL,NULL,NULL,NULL,'MXN'),(9,NULL,'PROARNCRI8','Crimpadora de terminales','Crimpadora','Linea de arneses','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Operativo','Crimpadora de terminales',NULL,NULL,NULL,NULL,NULL,NULL,21756.84,700.00,10878.42,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 16:10:00','2026-07-14 16:46:51',NULL,NULL,NULL,NULL,NULL,NULL,'MXN'),(10,NULL,'PROARNCRI9','Crimpadora de terminales','Crimpadora','Linea de arneses','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Operativo','Crimpadora de terminales',NULL,NULL,NULL,NULL,NULL,NULL,19943.77,700.00,9971.89,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 16:10:47','2026-07-14 16:48:29',NULL,NULL,NULL,NULL,NULL,NULL,'MXN'),(11,NULL,'PROARNDES10','Desforradora de cable','Desforradora','Linea de arneses','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Operativo','Desforradora de cable',NULL,NULL,NULL,NULL,NULL,NULL,20000.00,300.00,10000.00,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 16:11:32','2026-07-14 16:49:11',NULL,NULL,NULL,NULL,NULL,NULL,'MXN'),(12,NULL,'PROTARMAQ11','Maquina de ola','Maquina de ola','Producci├│n','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Fuera de Servicio','Maquina de ola',NULL,NULL,NULL,NULL,NULL,NULL,100000.00,1200.00,50000.00,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 16:12:13','2026-07-14 16:49:29',NULL,NULL,NULL,NULL,NULL,NULL,'MXN'),(13,2,'PROSMTPIC12','PICK & PLACE','SMT','Linea de SMT','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Operativo','SMT Surface-Mount Technology - Tecnolog├¡a de Montaje Superficial',NULL,NULL,NULL,NULL,NULL,NULL,2000000.00,4000.00,1000000.00,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 16:17:38','2026-07-14 16:51:31',NULL,NULL,NULL,NULL,NULL,NULL,'MXN'),(14,NULL,'PROARNDES13','Desforradora de cable','Desforradora','Linea de arneses','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Fuera de Servicio','Desforradora de cable roja',NULL,NULL,NULL,NULL,NULL,NULL,11000.00,50.00,5500.00,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 16:21:23','2026-07-14 16:51:46',NULL,NULL,NULL,NULL,NULL,NULL,'MXN'),(15,NULL,'PROARNEXT14','Extractor de humo','Extractor de humo','Linea de arneses','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Operativo','Extractor de humo peque├▒o',NULL,NULL,NULL,NULL,NULL,NULL,1080.00,50.00,540.00,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 16:22:17','2026-07-14 17:14:54',NULL,NULL,NULL,NULL,NULL,NULL,'MXN'),(16,NULL,'PROTAREXT15','Extractor de humo','Extractor de humo','Linea de Tarjetas','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Operativo','Extractor de humo',NULL,NULL,NULL,NULL,NULL,NULL,1081.00,50.00,540.50,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 16:23:01','2026-07-14 17:15:17',NULL,NULL,NULL,NULL,NULL,NULL,'MXN'),(17,NULL,'PROTAREXT16','Extractor de humo','Extractor de humo','Linea de Tarjetas','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Operativo','Extractor de humo',NULL,NULL,NULL,NULL,NULL,NULL,1081.00,50.00,540.50,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 16:23:44','2026-07-14 17:15:47',NULL,NULL,NULL,NULL,NULL,NULL,'MXN'),(18,NULL,'PROTAREXT17','Extractor de humo','Extractor de humo','Linea de Tarjetas','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Operativo','Extractor de humo',NULL,NULL,NULL,NULL,NULL,NULL,10081.00,50.00,5040.50,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 16:28:19','2026-07-14 17:16:59',NULL,NULL,NULL,NULL,NULL,NULL,'MXN'),(19,NULL,'PROENSTAL18','Taladro de banco','Taladro de banco','Linea de ensambles mecanicos','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Operativo','Taladro de banco',NULL,NULL,NULL,NULL,NULL,NULL,12000.00,50.00,6000.00,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 16:28:57','2026-07-14 17:17:23',NULL,NULL,NULL,NULL,NULL,NULL,'MXN'),(20,NULL,'PROENSESM19','Esmeril','Esmeril','Linea de ensambles mecanicos','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Operativo','Esmeril',NULL,NULL,NULL,NULL,NULL,NULL,1650.00,50.00,825.00,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 16:29:36','2026-07-14 17:17:37',NULL,NULL,NULL,NULL,NULL,NULL,'MXN'),(21,NULL,'PROLABEST20','Estaci├│n Multifuncional','Estaci├│n Multifuncional','Laboratorio','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Operativo','Estaci├│n multifuncional con herramientas para soldar, sopletear, etc.',NULL,NULL,NULL,NULL,NULL,NULL,46000.00,100.00,23000.00,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 16:30:54','2026-07-14 17:17:51',NULL,NULL,NULL,NULL,NULL,NULL,'MXN'),(22,NULL,'PRON-APAT23','Patin Hidraulico','Patin','Producci├│n','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Operativo','Patin Hidraulico',NULL,NULL,NULL,NULL,NULL,NULL,10000.00,50.00,5000.00,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 16:32:03','2026-07-14 17:18:21',NULL,NULL,NULL,NULL,NULL,NULL,'MXN'),(23,NULL,'PRON-APAT24','Patin Hidraulico','Patin','Producci├│n','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Operativo','Patin Hidraulico',NULL,NULL,NULL,NULL,NULL,NULL,10000.00,50.00,5000.00,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 16:32:40','2026-07-14 17:18:45',NULL,NULL,NULL,NULL,NULL,NULL,'MXN'),(24,NULL,'PRON-APAT25','Patin Hidraulico','Patin','Producci├│n','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Operativo','Patin Hidraulico',NULL,NULL,NULL,NULL,NULL,NULL,10000.00,50.00,5000.00,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 16:33:52','2026-07-14 17:18:57',NULL,NULL,NULL,NULL,NULL,NULL,'MXN'),(25,NULL,'PRON-APAT26','Patin Hidraulico','Patin','Producci├│n','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Operativo','Patin Hidraulico',NULL,NULL,NULL,NULL,NULL,NULL,10000.00,50.00,5000.00,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 16:34:26','2026-07-14 17:19:09',NULL,NULL,NULL,NULL,NULL,NULL,'MXN'),(26,NULL,'PROPRUETI28','Maquina de imprimir etiquetas','Etiquetadora','Linea de pruebas','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Operativo','Maquina de imprimir etiquetas',NULL,NULL,NULL,NULL,NULL,NULL,131627.50,400.00,65813.75,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 17:22:56','2026-07-14 17:22:56',NULL,NULL,NULL,NULL,NULL,NULL,'MXN'),(27,3,'PROPRUFIX29','Fixture de prueba rapida','Fixture','Linea de pruebas','Centro de Transformacion Tecnol├│gica',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,0,NULL,'Operativo','Fixture de prueba rapida, ayuda a probar el funcionamiento de las barras BEA',NULL,NULL,NULL,NULL,NULL,NULL,25000.00,300.00,12500.00,NULL,NULL,NULL,NULL,NULL,0,NULL,0,NULL,'2026-07-14 17:25:44','2026-07-14 17:25:44',NULL,NULL,NULL,NULL,NULL,NULL,'MXN');
/*!40000 ALTER TABLE `equipment` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `equipment_reading`
--

DROP TABLE IF EXISTS `equipment_reading`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `equipment_reading` (
  `id` int NOT NULL AUTO_INCREMENT,
  `equipment_id` int NOT NULL,
  `reading_value` float NOT NULL,
  `reading_date` datetime DEFAULT NULL,
  `operator_id` int DEFAULT NULL,
  `notes` text,
  PRIMARY KEY (`id`),
  KEY `equipment_id` (`equipment_id`),
  KEY `operator_id` (`operator_id`),
  CONSTRAINT `equipment_reading_ibfk_1` FOREIGN KEY (`equipment_id`) REFERENCES `equipment` (`id`),
  CONSTRAINT `equipment_reading_ibfk_2` FOREIGN KEY (`operator_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `equipment_reading`
--

LOCK TABLES `equipment_reading` WRITE;
/*!40000 ALTER TABLE `equipment_reading` DISABLE KEYS */;
/*!40000 ALTER TABLE `equipment_reading` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `equipment_spare_parts`
--

DROP TABLE IF EXISTS `equipment_spare_parts`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `equipment_spare_parts` (
  `id` int NOT NULL AUTO_INCREMENT,
  `equipment_id` int NOT NULL,
  `spare_part_id` int NOT NULL,
  `quantity_required` int DEFAULT NULL,
  `notes` text,
  PRIMARY KEY (`id`),
  UNIQUE KEY `unique_equipment_spare` (`equipment_id`,`spare_part_id`),
  KEY `spare_part_id` (`spare_part_id`),
  CONSTRAINT `equipment_spare_parts_ibfk_1` FOREIGN KEY (`equipment_id`) REFERENCES `equipment` (`id`),
  CONSTRAINT `equipment_spare_parts_ibfk_2` FOREIGN KEY (`spare_part_id`) REFERENCES `spare_parts` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `equipment_spare_parts`
--

LOCK TABLES `equipment_spare_parts` WRITE;
/*!40000 ALTER TABLE `equipment_spare_parts` DISABLE KEYS */;
/*!40000 ALTER TABLE `equipment_spare_parts` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `exchange_rates`
--

DROP TABLE IF EXISTS `exchange_rates`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `exchange_rates` (
  `id` int NOT NULL AUTO_INCREMENT,
  `from_currency_id` int NOT NULL,
  `to_currency_id` int NOT NULL,
  `rate` decimal(20,10) NOT NULL,
  `date` date NOT NULL,
  `created_at` datetime DEFAULT NULL,
  `updated_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `unique_currency_pair_date` (`from_currency_id`,`to_currency_id`,`date`),
  KEY `to_currency_id` (`to_currency_id`),
  CONSTRAINT `exchange_rates_ibfk_1` FOREIGN KEY (`from_currency_id`) REFERENCES `currencies` (`id`),
  CONSTRAINT `exchange_rates_ibfk_2` FOREIGN KEY (`to_currency_id`) REFERENCES `currencies` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=7 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `exchange_rates`
--

LOCK TABLES `exchange_rates` WRITE;
/*!40000 ALTER TABLE `exchange_rates` DISABLE KEYS */;
INSERT INTO `exchange_rates` VALUES (1,1,2,0.0571730000,'2026-07-14','2026-07-14 15:55:16','2026-07-14 15:55:16'),(2,1,3,0.0500460000,'2026-07-14','2026-07-14 15:55:17','2026-07-14 15:55:17'),(3,2,1,17.4908090000,'2026-07-14','2026-07-14 15:55:18','2026-07-14 15:55:18'),(4,2,3,0.8753500000,'2026-07-14','2026-07-14 15:55:18','2026-07-14 15:55:18'),(5,3,1,19.9815000000,'2026-07-14','2026-07-14 15:55:19','2026-07-14 15:55:19'),(6,3,2,1.1424000000,'2026-07-14','2026-07-14 15:55:21','2026-07-14 15:55:21');
/*!40000 ALTER TABLE `exchange_rates` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `external_service_documents`
--

DROP TABLE IF EXISTS `external_service_documents`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `external_service_documents` (
  `id` int NOT NULL AUTO_INCREMENT,
  `service_id` int NOT NULL,
  `document_type` enum('cotizacion','factura','evidencia','otros') NOT NULL,
  `filename` varchar(255) NOT NULL,
  `original_filename` varchar(255) NOT NULL,
  `file_path` varchar(500) NOT NULL,
  `file_size` int DEFAULT NULL,
  `file_type` varchar(100) DEFAULT NULL,
  `description` varchar(500) DEFAULT NULL,
  `uploaded_by_id` int NOT NULL,
  `uploaded_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `service_id` (`service_id`),
  KEY `uploaded_by_id` (`uploaded_by_id`),
  CONSTRAINT `external_service_documents_ibfk_1` FOREIGN KEY (`service_id`) REFERENCES `external_services` (`id`) ON DELETE CASCADE,
  CONSTRAINT `external_service_documents_ibfk_2` FOREIGN KEY (`uploaded_by_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `external_service_documents`
--

LOCK TABLES `external_service_documents` WRITE;
/*!40000 ALTER TABLE `external_service_documents` DISABLE KEYS */;
/*!40000 ALTER TABLE `external_service_documents` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `external_service_history`
--

DROP TABLE IF EXISTS `external_service_history`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `external_service_history` (
  `id` int NOT NULL AUTO_INCREMENT,
  `service_id` int NOT NULL,
  `user_id` int NOT NULL,
  `action` enum('create','update','delete','restore') NOT NULL,
  `field_name` varchar(100) DEFAULT NULL,
  `old_value` text,
  `new_value` text,
  `created_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `service_id` (`service_id`),
  KEY `user_id` (`user_id`),
  CONSTRAINT `external_service_history_ibfk_1` FOREIGN KEY (`service_id`) REFERENCES `external_services` (`id`) ON DELETE CASCADE,
  CONSTRAINT `external_service_history_ibfk_2` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `external_service_history`
--

LOCK TABLES `external_service_history` WRITE;
/*!40000 ALTER TABLE `external_service_history` DISABLE KEYS */;
/*!40000 ALTER TABLE `external_service_history` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `external_services`
--

DROP TABLE IF EXISTS `external_services`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `external_services` (
  `id` int NOT NULL AUTO_INCREMENT,
  `code` varchar(20) NOT NULL,
  `title` varchar(200) NOT NULL,
  `description` text,
  `provider_name` varchar(200) DEFAULT NULL,
  `provider_contact` varchar(100) DEFAULT NULL,
  `cost` decimal(20,16) DEFAULT NULL,
  `currency_code` varchar(3) DEFAULT NULL COMMENT 'Moneda original del costo',
  `exchange_rate_to_base` decimal(20,10) DEFAULT NULL COMMENT 'Tasa de cambio de currency_code a moneda base en el momento del registro',
  `base_amount` decimal(20,16) DEFAULT NULL COMMENT 'Monto convertido a moneda base (opcional)',
  `start_date` date DEFAULT NULL,
  `end_date` date DEFAULT NULL,
  `affects_ram` tinyint(1) DEFAULT NULL,
  `equipment_id` int DEFAULT NULL,
  `work_order_id` int DEFAULT NULL,
  `status` enum('en_proceso','finalizado') DEFAULT NULL,
  `is_deleted` tinyint(1) DEFAULT NULL,
  `created_by_id` int NOT NULL,
  `created_at` datetime DEFAULT NULL,
  `updated_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `code` (`code`),
  KEY `currency_code` (`currency_code`),
  KEY `equipment_id` (`equipment_id`),
  KEY `work_order_id` (`work_order_id`),
  KEY `created_by_id` (`created_by_id`),
  CONSTRAINT `external_services_ibfk_1` FOREIGN KEY (`currency_code`) REFERENCES `currencies` (`code`),
  CONSTRAINT `external_services_ibfk_2` FOREIGN KEY (`equipment_id`) REFERENCES `equipment` (`id`),
  CONSTRAINT `external_services_ibfk_3` FOREIGN KEY (`work_order_id`) REFERENCES `work_orders` (`id`),
  CONSTRAINT `external_services_ibfk_4` FOREIGN KEY (`created_by_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `external_services`
--

LOCK TABLES `external_services` WRITE;
/*!40000 ALTER TABLE `external_services` DISABLE KEYS */;
/*!40000 ALTER TABLE `external_services` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `frequency_group_equipments`
--

DROP TABLE IF EXISTS `frequency_group_equipments`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `frequency_group_equipments` (
  `group_id` int NOT NULL,
  `equipment_id` int NOT NULL,
  PRIMARY KEY (`group_id`,`equipment_id`),
  KEY `equipment_id` (`equipment_id`),
  CONSTRAINT `frequency_group_equipments_ibfk_1` FOREIGN KEY (`group_id`) REFERENCES `frequency_groups` (`id`),
  CONSTRAINT `frequency_group_equipments_ibfk_2` FOREIGN KEY (`equipment_id`) REFERENCES `equipment` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `frequency_group_equipments`
--

LOCK TABLES `frequency_group_equipments` WRITE;
/*!40000 ALTER TABLE `frequency_group_equipments` DISABLE KEYS */;
/*!40000 ALTER TABLE `frequency_group_equipments` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `frequency_groups`
--

DROP TABLE IF EXISTS `frequency_groups`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `frequency_groups` (
  `id` int NOT NULL AUTO_INCREMENT,
  `name` varchar(200) NOT NULL,
  `description` text,
  `freq_type` varchar(20) NOT NULL,
  `freq_value` int NOT NULL,
  `tolerance_days` int DEFAULT NULL,
  `responsible_role` varchar(20) NOT NULL,
  `requires_shutdown` tinyint(1) DEFAULT NULL,
  `is_legal_requirement` tinyint(1) DEFAULT NULL,
  `legal_reference` varchar(100) DEFAULT NULL,
  `is_active` tinyint(1) DEFAULT NULL,
  `created_at` datetime DEFAULT NULL,
  `assigned_to_id` int DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `assigned_to_id` (`assigned_to_id`),
  CONSTRAINT `frequency_groups_ibfk_1` FOREIGN KEY (`assigned_to_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `frequency_groups`
--

LOCK TABLES `frequency_groups` WRITE;
/*!40000 ALTER TABLE `frequency_groups` DISABLE KEYS */;
/*!40000 ALTER TABLE `frequency_groups` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `group_documents`
--

DROP TABLE IF EXISTS `group_documents`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `group_documents` (
  `id` int NOT NULL AUTO_INCREMENT,
  `group_id` int NOT NULL,
  `filename` varchar(255) NOT NULL,
  `original_filename` varchar(255) NOT NULL,
  `file_path` varchar(500) NOT NULL,
  `file_size` int DEFAULT NULL,
  `description` varchar(255) DEFAULT NULL,
  `uploaded_by_id` int DEFAULT NULL,
  `uploaded_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `group_id` (`group_id`),
  KEY `uploaded_by_id` (`uploaded_by_id`),
  CONSTRAINT `group_documents_ibfk_1` FOREIGN KEY (`group_id`) REFERENCES `frequency_groups` (`id`),
  CONSTRAINT `group_documents_ibfk_2` FOREIGN KEY (`uploaded_by_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `group_documents`
--

LOCK TABLES `group_documents` WRITE;
/*!40000 ALTER TABLE `group_documents` DISABLE KEYS */;
/*!40000 ALTER TABLE `group_documents` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `inventory_stocks`
--

DROP TABLE IF EXISTS `inventory_stocks`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `inventory_stocks` (
  `id` int NOT NULL AUTO_INCREMENT,
  `spare_part_id` int NOT NULL,
  `warehouse` varchar(50) DEFAULT NULL,
  `location_shelf` varchar(50) DEFAULT NULL,
  `minimum_stock` int DEFAULT NULL,
  `maximum_stock` int DEFAULT NULL,
  `reorder_point` int DEFAULT NULL,
  `current_stock` int DEFAULT NULL,
  `last_count_date` date DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `unique_spare_warehouse` (`spare_part_id`,`warehouse`),
  CONSTRAINT `inventory_stocks_ibfk_1` FOREIGN KEY (`spare_part_id`) REFERENCES `spare_parts` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `inventory_stocks`
--

LOCK TABLES `inventory_stocks` WRITE;
/*!40000 ALTER TABLE `inventory_stocks` DISABLE KEYS */;
/*!40000 ALTER TABLE `inventory_stocks` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `license_limits`
--

DROP TABLE IF EXISTS `license_limits`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `license_limits` (
  `id` int NOT NULL AUTO_INCREMENT,
  `limit_type` varchar(50) NOT NULL,
  `max_records` int NOT NULL,
  `current_count` int DEFAULT NULL,
  `last_reset` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `limit_type` (`limit_type`)
) ENGINE=InnoDB AUTO_INCREMENT=7 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `license_limits`
--

LOCK TABLES `license_limits` WRITE;
/*!40000 ALTER TABLE `license_limits` DISABLE KEYS */;
INSERT INTO `license_limits` VALUES (1,'work_orders',0,0,'2026-07-14 14:20:38'),(2,'equipment',0,17,'2026-07-14 14:20:38'),(3,'spare_parts',0,0,'2026-07-14 14:20:38'),(4,'preventive_groups',0,0,'2026-07-14 14:20:38'),(5,'line_stops',0,0,'2026-07-14 14:20:38'),(6,'users',0,0,'2026-07-14 14:20:38');
/*!40000 ALTER TABLE `license_limits` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `line_stop_history`
--

DROP TABLE IF EXISTS `line_stop_history`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `line_stop_history` (
  `id` int NOT NULL AUTO_INCREMENT,
  `line_stop_id` int NOT NULL,
  `user_id` int NOT NULL,
  `user_role` varchar(20) DEFAULT NULL,
  `action` varchar(50) NOT NULL,
  `decision` tinyint(1) DEFAULT NULL,
  `comment` text,
  `timestamp` datetime DEFAULT NULL,
  `elapsed_seconds` int DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `line_stop_id` (`line_stop_id`),
  KEY `user_id` (`user_id`),
  CONSTRAINT `line_stop_history_ibfk_1` FOREIGN KEY (`line_stop_id`) REFERENCES `line_stops` (`id`),
  CONSTRAINT `line_stop_history_ibfk_2` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `line_stop_history`
--

LOCK TABLES `line_stop_history` WRITE;
/*!40000 ALTER TABLE `line_stop_history` DISABLE KEYS */;
/*!40000 ALTER TABLE `line_stop_history` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `line_stops`
--

DROP TABLE IF EXISTS `line_stops`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `line_stops` (
  `id` int NOT NULL AUTO_INCREMENT,
  `area` varchar(100) NOT NULL,
  `area_id` int DEFAULT NULL,
  `started_by_id` int NOT NULL,
  `started_at` datetime NOT NULL,
  `initial_comment` text,
  `status` enum('PENDING','DISCARDED','CONFIRMED','RESOLVED') NOT NULL,
  `supervisor_decision` tinyint(1) DEFAULT NULL,
  `supervisor_comment` text,
  `supervisor_decided_at` datetime DEFAULT NULL,
  `supervisor_id` int DEFAULT NULL,
  `manager_decision` tinyint(1) DEFAULT NULL,
  `manager_comment` text,
  `manager_decided_at` datetime DEFAULT NULL,
  `manager_id` int DEFAULT NULL,
  `resolved_at` datetime DEFAULT NULL,
  `resolved_by_id` int DEFAULT NULL,
  `resolution_comment` text,
  `total_duration_seconds` int DEFAULT NULL,
  `downtime_hours` float DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `area_id` (`area_id`),
  KEY `started_by_id` (`started_by_id`),
  KEY `supervisor_id` (`supervisor_id`),
  KEY `manager_id` (`manager_id`),
  KEY `resolved_by_id` (`resolved_by_id`),
  CONSTRAINT `line_stops_ibfk_1` FOREIGN KEY (`area_id`) REFERENCES `areas` (`id`),
  CONSTRAINT `line_stops_ibfk_2` FOREIGN KEY (`started_by_id`) REFERENCES `users` (`id`),
  CONSTRAINT `line_stops_ibfk_3` FOREIGN KEY (`supervisor_id`) REFERENCES `users` (`id`),
  CONSTRAINT `line_stops_ibfk_4` FOREIGN KEY (`manager_id`) REFERENCES `users` (`id`),
  CONSTRAINT `line_stops_ibfk_5` FOREIGN KEY (`resolved_by_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `line_stops`
--

LOCK TABLES `line_stops` WRITE;
/*!40000 ALTER TABLE `line_stops` DISABLE KEYS */;
/*!40000 ALTER TABLE `line_stops` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `minute_attachments`
--

DROP TABLE IF EXISTS `minute_attachments`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `minute_attachments` (
  `id` int NOT NULL AUTO_INCREMENT,
  `entity_type` enum('minute','task') NOT NULL,
  `entity_id` int NOT NULL,
  `filename` varchar(255) NOT NULL,
  `stored_filename` varchar(255) NOT NULL,
  `file_path` varchar(500) NOT NULL,
  `file_size` int NOT NULL,
  `mime_type` varchar(100) DEFAULT NULL,
  `description` text,
  `uploaded_by_id` int NOT NULL,
  `uploaded_at` datetime DEFAULT NULL,
  `is_deleted` tinyint(1) DEFAULT NULL,
  `deleted_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `uploaded_by_id` (`uploaded_by_id`),
  CONSTRAINT `minute_attachments_ibfk_1` FOREIGN KEY (`uploaded_by_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `minute_attachments`
--

LOCK TABLES `minute_attachments` WRITE;
/*!40000 ALTER TABLE `minute_attachments` DISABLE KEYS */;
/*!40000 ALTER TABLE `minute_attachments` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `minute_comments`
--

DROP TABLE IF EXISTS `minute_comments`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `minute_comments` (
  `id` int NOT NULL AUTO_INCREMENT,
  `minute_id` int NOT NULL,
  `user_id` int NOT NULL,
  `comment` text NOT NULL,
  `created_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `minute_id` (`minute_id`),
  KEY `user_id` (`user_id`),
  CONSTRAINT `minute_comments_ibfk_1` FOREIGN KEY (`minute_id`) REFERENCES `minutes` (`id`),
  CONSTRAINT `minute_comments_ibfk_2` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `minute_comments`
--

LOCK TABLES `minute_comments` WRITE;
/*!40000 ALTER TABLE `minute_comments` DISABLE KEYS */;
/*!40000 ALTER TABLE `minute_comments` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `minute_participants`
--

DROP TABLE IF EXISTS `minute_participants`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `minute_participants` (
  `id` int NOT NULL AUTO_INCREMENT,
  `minute_id` int NOT NULL,
  `user_id` int NOT NULL,
  `joined_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `unique_minute_user` (`minute_id`,`user_id`),
  KEY `user_id` (`user_id`),
  CONSTRAINT `minute_participants_ibfk_1` FOREIGN KEY (`minute_id`) REFERENCES `minutes` (`id`),
  CONSTRAINT `minute_participants_ibfk_2` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `minute_participants`
--

LOCK TABLES `minute_participants` WRITE;
/*!40000 ALTER TABLE `minute_participants` DISABLE KEYS */;
/*!40000 ALTER TABLE `minute_participants` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `minute_tasks`
--

DROP TABLE IF EXISTS `minute_tasks`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `minute_tasks` (
  `id` int NOT NULL AUTO_INCREMENT,
  `minute_id` int NOT NULL,
  `description` text NOT NULL,
  `due_date` datetime DEFAULT NULL,
  `parent_task_id` int DEFAULT NULL,
  `order` int DEFAULT NULL,
  `status` varchar(20) DEFAULT NULL,
  `progress` int DEFAULT NULL,
  `is_deleted` tinyint(1) DEFAULT NULL,
  `created_at` datetime DEFAULT NULL,
  `completed_at` datetime DEFAULT NULL,
  `notes` text,
  `completed_by_id` int DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `minute_id` (`minute_id`),
  KEY `parent_task_id` (`parent_task_id`),
  KEY `completed_by_id` (`completed_by_id`),
  CONSTRAINT `minute_tasks_ibfk_1` FOREIGN KEY (`minute_id`) REFERENCES `minutes` (`id`),
  CONSTRAINT `minute_tasks_ibfk_2` FOREIGN KEY (`parent_task_id`) REFERENCES `minute_tasks` (`id`),
  CONSTRAINT `minute_tasks_ibfk_3` FOREIGN KEY (`completed_by_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `minute_tasks`
--

LOCK TABLES `minute_tasks` WRITE;
/*!40000 ALTER TABLE `minute_tasks` DISABLE KEYS */;
/*!40000 ALTER TABLE `minute_tasks` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `minutes`
--

DROP TABLE IF EXISTS `minutes`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `minutes` (
  `id` int NOT NULL AUTO_INCREMENT,
  `title` varchar(200) NOT NULL,
  `description` text,
  `topic` varchar(100) DEFAULT NULL,
  `meeting_date` datetime DEFAULT NULL,
  `status` varchar(20) DEFAULT NULL,
  `created_by_id` int NOT NULL,
  `created_at` datetime DEFAULT NULL,
  `updated_at` datetime DEFAULT NULL,
  `closed_at` datetime DEFAULT NULL,
  `closed_by_id` int DEFAULT NULL,
  `is_deleted` tinyint(1) DEFAULT NULL,
  `deleted_at` datetime DEFAULT NULL,
  `deleted_by_id` int DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `created_by_id` (`created_by_id`),
  KEY `closed_by_id` (`closed_by_id`),
  KEY `deleted_by_id` (`deleted_by_id`),
  CONSTRAINT `minutes_ibfk_1` FOREIGN KEY (`created_by_id`) REFERENCES `users` (`id`),
  CONSTRAINT `minutes_ibfk_2` FOREIGN KEY (`closed_by_id`) REFERENCES `users` (`id`),
  CONSTRAINT `minutes_ibfk_3` FOREIGN KEY (`deleted_by_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `minutes`
--

LOCK TABLES `minutes` WRITE;
/*!40000 ALTER TABLE `minutes` DISABLE KEYS */;
/*!40000 ALTER TABLE `minutes` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `notification_rules`
--

DROP TABLE IF EXISTS `notification_rules`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `notification_rules` (
  `id` int NOT NULL AUTO_INCREMENT,
  `name` varchar(100) NOT NULL,
  `description` text,
  `event_type` varchar(50) NOT NULL,
  `is_active` tinyint(1) DEFAULT NULL,
  `throttling_hours` int DEFAULT NULL,
  `escalation_hours` int DEFAULT NULL,
  `escalation_target_role` varchar(20) DEFAULT NULL,
  `threshold_value` float DEFAULT NULL,
  `threshold_unit` varchar(20) DEFAULT NULL,
  `is_customizable` tinyint(1) DEFAULT NULL,
  `target_roles` varchar(100) DEFAULT NULL,
  `recipient_config` json DEFAULT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=26 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `notification_rules`
--

LOCK TABLES `notification_rules` WRITE;
/*!40000 ALTER TABLE `notification_rules` DISABLE KEYS */;
INSERT INTO `notification_rules` VALUES (1,'OT asignada','Cuando se asigna una orden de trabajo a un tecnico','work_order_assigned',1,0,NULL,NULL,NULL,NULL,1,'','null'),(2,'OT completada','Cuando una orden de trabajo se marca como completada','work_order_completed',1,0,NULL,NULL,NULL,NULL,1,'','null'),(3,'OT vencida (7 dias sin iniciar)','Una orden lleva mas de 7 dias en estado \"asignada\" sin iniciarse','work_order_overdue',1,24,2,'supervisor',7,'days',1,'','null'),(4,'Equipo critico con vida util restante baja','Vida restante < 10% de la estimada','equipment_life_critical',1,168,NULL,NULL,10,'percent',1,'supervisor,admin','null'),(5,'Mantenimiento preventivo proximo','Faltan 5 dias para el mantenimiento preventivo programado','preventive_due_soon',1,24,NULL,NULL,5,'days',1,'tecnico,supervisor','null'),(6,'Tarea preventiva vencida','Notifica cuando una tarea preventiva ya ha pasado su fecha','preventive_overdue',1,24,NULL,NULL,0,'days',1,'tecnico,supervisor','null'),(7,'Ejecucion de preventivo completada','Notifica cuando se ejecuta y cierra una orden preventiva','preventive_executed',1,1,NULL,NULL,NULL,NULL,1,'supervisor,admin','null'),(8,'Preventivo reprogramado','Notifica cuando se reprograma una tarea preventiva','preventive_rescheduled',1,1,NULL,NULL,NULL,NULL,1,'tecnico,supervisor','null'),(9,'Stock minimo alcanzado','Notifica cuando el stock actual es menor o igual al stock minimo','inventory_low_stock',1,24,NULL,NULL,NULL,NULL,1,'supervisor,admin','null'),(10,'Punto de pedido alcanzado','Notifica cuando el stock actual es menor o igual al punto de pedido','inventory_reorder_point',1,24,NULL,NULL,NULL,NULL,1,'supervisor,admin','null'),(11,'Paro pendiente sin confirmar','Notifica a supervisores cuando un paro lleva X minutos sin confirmar','line_stop_pending_timeout',1,1,NULL,NULL,30,'minutes',1,'supervisor','null'),(12,'Paro confirmado sin resolver','Notifica a gerentes cuando un paro confirmado lleva X minutos sin resolver','line_stop_confirmed_timeout',1,1,NULL,NULL,60,'minutes',1,'manager','null'),(13,'Escalacion paro pendiente','Escala a gerentes cuando un paro pendiente lleva X minutos sin atencion','line_stop_pending_escalation',1,2,NULL,NULL,45,'minutes',1,'manager','null'),(14,'Paro iniciado','Cuando se crea un nuevo paro de linea','line_stop_started',1,1,NULL,NULL,NULL,NULL,1,'supervisor,manager','null'),(15,'Paro creado (lider)','Cuando un lider crea un nuevo paro de linea','line_stop_created',1,1,NULL,NULL,NULL,NULL,1,'supervisor','null'),(16,'Paro creado por supervisor','Cuando un supervisor crea un paro (auto-confirmado)','line_stop_supervisor_created',1,1,NULL,NULL,NULL,NULL,1,'manager,supervisor','null'),(17,'Paro confirmado por supervisor','Cuando un supervisor confirma un paro como real (notifica a gerentes)','line_stop_confirmed',1,1,NULL,NULL,NULL,NULL,1,'manager','null'),(18,'Paro descartado por supervisor','Cuando un supervisor descarta un paro (notifica al lider)','line_stop_discarded',1,1,NULL,NULL,NULL,NULL,1,'line_leader','null'),(19,'Paro confirmado por gerente','Cuando un gerente confirma un paro','line_stop_manager_confirmed',1,1,NULL,NULL,NULL,NULL,1,'supervisor,admin','null'),(20,'Paro descartado por gerente','Cuando un gerente descarta un paro','line_stop_manager_discarded',1,1,NULL,NULL,NULL,NULL,1,'supervisor,admin','null'),(21,'Paro oficialmente confirmado','Cuando un gerente confirma oficialmente un paro (notifica a todos)','line_stop_official',1,1,NULL,NULL,NULL,NULL,1,'all','null'),(22,'Paro resuelto','Cuando se finaliza un paro de linea','line_stop_resolved',1,1,NULL,NULL,NULL,NULL,1,'supervisor,manager,admin','null'),(23,'Paro cancelado','Cuando se cancela un paro pendiente','line_stop_cancelled',1,1,NULL,NULL,NULL,NULL,1,'supervisor,manager,admin','null'),(24,'Paro confirmado por supervisor (UI)','Cuando un supervisor confirma un paro como real (notifica a todos)','line_stop_supervisor_confirmed',1,1,NULL,NULL,NULL,NULL,1,'all','null'),(25,'Paro descartado por supervisor (UI)','Cuando un supervisor descarta un paro (notifica a todos)','line_stop_supervisor_discarded',1,1,NULL,NULL,NULL,NULL,1,'all','null');
/*!40000 ALTER TABLE `notification_rules` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `notifications`
--

DROP TABLE IF EXISTS `notifications`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `notifications` (
  `id` int NOT NULL AUTO_INCREMENT,
  `user_id` int NOT NULL,
  `rule_id` int DEFAULT NULL,
  `title` varchar(200) NOT NULL,
  `message` text NOT NULL,
  `is_read` tinyint(1) DEFAULT NULL,
  `created_at` datetime DEFAULT NULL,
  `link` varchar(500) DEFAULT NULL,
  `related_id` int DEFAULT NULL,
  `last_sent_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `user_id` (`user_id`),
  KEY `rule_id` (`rule_id`),
  CONSTRAINT `notifications_ibfk_1` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`),
  CONSTRAINT `notifications_ibfk_2` FOREIGN KEY (`rule_id`) REFERENCES `notification_rules` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `notifications`
--

LOCK TABLES `notifications` WRITE;
/*!40000 ALTER TABLE `notifications` DISABLE KEYS */;
/*!40000 ALTER TABLE `notifications` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `pdf_template_configs`
--

DROP TABLE IF EXISTS `pdf_template_configs`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `pdf_template_configs` (
  `id` int NOT NULL AUTO_INCREMENT,
  `template_id` int NOT NULL,
  `header_left` text,
  `header_center` text,
  `header_right` text,
  `header_left_img` varchar(255) DEFAULT NULL,
  `header_center_img` varchar(255) DEFAULT NULL,
  `header_right_img` varchar(255) DEFAULT NULL,
  `header_left_img_width` int DEFAULT NULL,
  `header_center_img_width` int DEFAULT NULL,
  `header_right_img_width` int DEFAULT NULL,
  `footer_left` text,
  `footer_center` text,
  `footer_right` text,
  `footer_left_img` varchar(255) DEFAULT NULL,
  `footer_center_img` varchar(255) DEFAULT NULL,
  `footer_right_img` varchar(255) DEFAULT NULL,
  `footer_left_img_width` int DEFAULT NULL,
  `footer_center_img_width` int DEFAULT NULL,
  `footer_right_img_width` int DEFAULT NULL,
  `use_company_logo` tinyint(1) DEFAULT NULL,
  `use_company_name` tinyint(1) DEFAULT NULL,
  `updated_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `template_id` (`template_id`),
  CONSTRAINT `pdf_template_configs_ibfk_1` FOREIGN KEY (`template_id`) REFERENCES `pdf_templates` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `pdf_template_configs`
--

LOCK TABLES `pdf_template_configs` WRITE;
/*!40000 ALTER TABLE `pdf_template_configs` DISABLE KEYS */;
/*!40000 ALTER TABLE `pdf_template_configs` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `pdf_templates`
--

DROP TABLE IF EXISTS `pdf_templates`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `pdf_templates` (
  `id` int NOT NULL AUTO_INCREMENT,
  `key` varchar(50) NOT NULL,
  `name` varchar(100) NOT NULL,
  `description` varchar(255) DEFAULT NULL,
  `is_active` tinyint(1) DEFAULT NULL,
  `created_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `key` (`key`)
) ENGINE=InnoDB AUTO_INCREMENT=6 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `pdf_templates`
--

LOCK TABLES `pdf_templates` WRITE;
/*!40000 ALTER TABLE `pdf_templates` DISABLE KEYS */;
INSERT INTO `pdf_templates` VALUES (1,'work_order','Orden de Trabajo (Correctivo)','Reporte est├índar para ├│rdenes correctivas',1,'2026-07-14 14:20:38'),(2,'preventive_work_order','Orden de Trabajo Preventivo','Reporte para mantenimiento preventivo con checklist',1,'2026-07-14 14:20:38'),(3,'minute_report','Reporte de Minuta','Reporte detallado de minutas, tareas, historial y comentarios',1,'2026-07-14 14:20:38'),(4,'line_stop_report','Reporte de Paro de L├¡nea','Reporte detallado de paros de l├¡nea',1,'2026-07-14 14:20:38'),(5,'external_service_report','Reporte de Servicio Externo','Reporte para servicios de mantenimiento externo',1,'2026-07-14 14:20:38');
/*!40000 ALTER TABLE `pdf_templates` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `preventive_activities`
--

DROP TABLE IF EXISTS `preventive_activities`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `preventive_activities` (
  `id` int NOT NULL AUTO_INCREMENT,
  `equipment_id` int DEFAULT NULL,
  `group_id` int DEFAULT NULL,
  `code` varchar(50) NOT NULL,
  `name` varchar(200) NOT NULL,
  `description` text,
  `instructions` text,
  `freq_type` varchar(20) DEFAULT NULL,
  `freq_value` int DEFAULT NULL,
  `tolerance_days` int DEFAULT NULL,
  `responsible_role` varchar(20) DEFAULT NULL,
  `requires_shutdown` tinyint(1) DEFAULT NULL,
  `tools_required` text,
  `spare_parts_required` text,
  `is_legal_requirement` tinyint(1) DEFAULT NULL,
  `legal_reference` varchar(100) DEFAULT NULL,
  `is_active` tinyint(1) DEFAULT NULL,
  `created_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `code` (`code`),
  KEY `equipment_id` (`equipment_id`),
  KEY `group_id` (`group_id`),
  CONSTRAINT `preventive_activities_ibfk_1` FOREIGN KEY (`equipment_id`) REFERENCES `equipment` (`id`),
  CONSTRAINT `preventive_activities_ibfk_2` FOREIGN KEY (`group_id`) REFERENCES `frequency_groups` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `preventive_activities`
--

LOCK TABLES `preventive_activities` WRITE;
/*!40000 ALTER TABLE `preventive_activities` DISABLE KEYS */;
/*!40000 ALTER TABLE `preventive_activities` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `preventive_execution_log`
--

DROP TABLE IF EXISTS `preventive_execution_log`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `preventive_execution_log` (
  `id` int NOT NULL AUTO_INCREMENT,
  `group_id` int NOT NULL,
  `equipment_id` int NOT NULL,
  `executed_at` datetime DEFAULT NULL,
  `executed_by_id` int DEFAULT NULL,
  `work_order_id` int DEFAULT NULL,
  `notes` text,
  `duration_minutes` int DEFAULT NULL,
  `completed_activities` int DEFAULT NULL,
  `total_activities` int DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `group_id` (`group_id`),
  KEY `equipment_id` (`equipment_id`),
  KEY `executed_by_id` (`executed_by_id`),
  KEY `work_order_id` (`work_order_id`),
  CONSTRAINT `preventive_execution_log_ibfk_1` FOREIGN KEY (`group_id`) REFERENCES `frequency_groups` (`id`),
  CONSTRAINT `preventive_execution_log_ibfk_2` FOREIGN KEY (`equipment_id`) REFERENCES `equipment` (`id`),
  CONSTRAINT `preventive_execution_log_ibfk_3` FOREIGN KEY (`executed_by_id`) REFERENCES `users` (`id`),
  CONSTRAINT `preventive_execution_log_ibfk_4` FOREIGN KEY (`work_order_id`) REFERENCES `work_orders` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `preventive_execution_log`
--

LOCK TABLES `preventive_execution_log` WRITE;
/*!40000 ALTER TABLE `preventive_execution_log` DISABLE KEYS */;
/*!40000 ALTER TABLE `preventive_execution_log` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `preventive_schedules`
--

DROP TABLE IF EXISTS `preventive_schedules`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `preventive_schedules` (
  `id` int NOT NULL AUTO_INCREMENT,
  `group_id` int DEFAULT NULL,
  `activity_id` int DEFAULT NULL,
  `equipment_id` int DEFAULT NULL,
  `last_completion_date` datetime DEFAULT NULL,
  `last_completion_notes` text,
  `next_due_date` datetime DEFAULT NULL,
  `last_counter_value` float DEFAULT NULL,
  `next_due_hours` float DEFAULT NULL,
  `is_postponed` tinyint(1) DEFAULT NULL,
  `postpone_reason` text,
  `postponed_by_id` int DEFAULT NULL,
  `status` varchar(20) DEFAULT NULL,
  `created_at` datetime DEFAULT NULL,
  `updated_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `group_id` (`group_id`),
  KEY `activity_id` (`activity_id`),
  KEY `equipment_id` (`equipment_id`),
  KEY `postponed_by_id` (`postponed_by_id`),
  CONSTRAINT `preventive_schedules_ibfk_1` FOREIGN KEY (`group_id`) REFERENCES `frequency_groups` (`id`),
  CONSTRAINT `preventive_schedules_ibfk_2` FOREIGN KEY (`activity_id`) REFERENCES `preventive_activities` (`id`),
  CONSTRAINT `preventive_schedules_ibfk_3` FOREIGN KEY (`equipment_id`) REFERENCES `equipment` (`id`),
  CONSTRAINT `preventive_schedules_ibfk_4` FOREIGN KEY (`postponed_by_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `preventive_schedules`
--

LOCK TABLES `preventive_schedules` WRITE;
/*!40000 ALTER TABLE `preventive_schedules` DISABLE KEYS */;
/*!40000 ALTER TABLE `preventive_schedules` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `report_config`
--

DROP TABLE IF EXISTS `report_config`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `report_config` (
  `id` int NOT NULL AUTO_INCREMENT,
  `template_id` int DEFAULT NULL,
  `template_name` varchar(50) DEFAULT NULL,
  `header_left` text,
  `header_center` text,
  `header_right` text,
  `header_left_img` varchar(255) DEFAULT NULL,
  `header_center_img` varchar(255) DEFAULT NULL,
  `header_right_img` varchar(255) DEFAULT NULL,
  `header_left_img_width` int DEFAULT NULL,
  `header_center_img_width` int DEFAULT NULL,
  `header_right_img_width` int DEFAULT NULL,
  `header_left_x` int DEFAULT NULL,
  `header_left_y` int DEFAULT NULL,
  `header_center_x` int DEFAULT NULL,
  `header_center_y` int DEFAULT NULL,
  `header_right_x` int DEFAULT NULL,
  `header_right_y` int DEFAULT NULL,
  `header_top_margin` int DEFAULT NULL,
  `footer_bottom_margin` int DEFAULT NULL,
  `footer_left_x` int DEFAULT NULL,
  `footer_left_y` int DEFAULT NULL,
  `footer_center_x` int DEFAULT NULL,
  `footer_center_y` int DEFAULT NULL,
  `footer_right_x` int DEFAULT NULL,
  `footer_right_y` int DEFAULT NULL,
  `footer_left` text,
  `footer_center` text,
  `footer_right` text,
  `footer_left_img` varchar(255) DEFAULT NULL,
  `footer_center_img` varchar(255) DEFAULT NULL,
  `footer_right_img` varchar(255) DEFAULT NULL,
  `footer_left_img_width` int DEFAULT NULL,
  `footer_center_img_width` int DEFAULT NULL,
  `footer_right_img_width` int DEFAULT NULL,
  `use_company_logo` tinyint(1) DEFAULT NULL,
  `use_company_name` tinyint(1) DEFAULT NULL,
  `header_html` text,
  `footer_html` text,
  `custom_header_image` varchar(255) DEFAULT NULL,
  `custom_footer_image` varchar(255) DEFAULT NULL,
  `updated_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `report_config`
--

LOCK TABLES `report_config` WRITE;
/*!40000 ALTER TABLE `report_config` DISABLE KEYS */;
/*!40000 ALTER TABLE `report_config` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `report_templates`
--

DROP TABLE IF EXISTS `report_templates`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `report_templates` (
  `id` int NOT NULL AUTO_INCREMENT,
  `name` varchar(100) NOT NULL,
  `display_name` varchar(100) NOT NULL,
  `description` text,
  `is_active` tinyint(1) DEFAULT NULL,
  `created_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `name` (`name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `report_templates`
--

LOCK TABLES `report_templates` WRITE;
/*!40000 ALTER TABLE `report_templates` DISABLE KEYS */;
/*!40000 ALTER TABLE `report_templates` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `settings`
--

DROP TABLE IF EXISTS `settings`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `settings` (
  `id` int NOT NULL AUTO_INCREMENT,
  `setting_key` varchar(100) NOT NULL,
  `setting_value` text,
  `updated_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `setting_key` (`setting_key`)
) ENGINE=InnoDB AUTO_INCREMENT=14 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `settings`
--

LOCK TABLES `settings` WRITE;
/*!40000 ALTER TABLE `settings` DISABLE KEYS */;
INSERT INTO `settings` VALUES (1,'timezone','America/Mexico_City','2026-07-14 14:20:38'),(2,'date_format','%d/%m/%Y','2026-07-14 14:20:38'),(3,'datetime_format','%d/%m/%Y %H:%M','2026-07-14 14:20:38'),(4,'company_name','Sistema de Gestion de Mantenimiento','2026-07-14 14:33:29'),(5,'base_currency_id','1','2026-07-14 14:20:38'),(6,'force_currency','true','2026-07-14 14:20:38'),(7,'brevo_enabled','true','2026-07-14 14:37:44'),(8,'brevo_api_key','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','2026-07-14 14:37:44'),(9,'brevo_from_email','luis.macias@sistemabea.mx','2026-07-14 14:37:44'),(10,'brevo_from_name','Luis Manuel Macias Pati├▒o','2026-07-14 14:37:44'),(11,'central_notification_email','mdtsistemabea@gmail.com','2026-07-14 14:37:44'),(12,'company_logo','uploads/logo/logo_20260714_155453.png','2026-07-14 15:54:53'),(13,'last_rate_update','2026-07-14T15:55:20.539312','2026-07-14 15:55:21');
/*!40000 ALTER TABLE `settings` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `spare_part_documents`
--

DROP TABLE IF EXISTS `spare_part_documents`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `spare_part_documents` (
  `id` int NOT NULL AUTO_INCREMENT,
  `spare_part_id` int NOT NULL,
  `filename` varchar(255) NOT NULL,
  `stored_filename` varchar(255) NOT NULL,
  `file_path` varchar(500) NOT NULL,
  `file_size` int DEFAULT NULL,
  `mime_type` varchar(100) DEFAULT NULL,
  `description` text,
  `uploaded_by_id` int DEFAULT NULL,
  `uploaded_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `spare_part_id` (`spare_part_id`),
  KEY `uploaded_by_id` (`uploaded_by_id`),
  CONSTRAINT `spare_part_documents_ibfk_1` FOREIGN KEY (`spare_part_id`) REFERENCES `spare_parts` (`id`),
  CONSTRAINT `spare_part_documents_ibfk_2` FOREIGN KEY (`uploaded_by_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `spare_part_documents`
--

LOCK TABLES `spare_part_documents` WRITE;
/*!40000 ALTER TABLE `spare_part_documents` DISABLE KEYS */;
/*!40000 ALTER TABLE `spare_part_documents` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `spare_part_movements`
--

DROP TABLE IF EXISTS `spare_part_movements`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `spare_part_movements` (
  `id` int NOT NULL AUTO_INCREMENT,
  `spare_part_id` int NOT NULL,
  `warehouse` varchar(50) DEFAULT NULL,
  `movement_type` enum('in','out') NOT NULL,
  `quantity` int NOT NULL,
  `reference_number` varchar(100) DEFAULT NULL,
  `description` text,
  `performed_by_id` int DEFAULT NULL,
  `work_order_id` int DEFAULT NULL,
  `preventive_execution_log_id` int DEFAULT NULL,
  `created_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `spare_part_id` (`spare_part_id`),
  KEY `performed_by_id` (`performed_by_id`),
  KEY `work_order_id` (`work_order_id`),
  KEY `preventive_execution_log_id` (`preventive_execution_log_id`),
  CONSTRAINT `spare_part_movements_ibfk_1` FOREIGN KEY (`spare_part_id`) REFERENCES `spare_parts` (`id`),
  CONSTRAINT `spare_part_movements_ibfk_2` FOREIGN KEY (`performed_by_id`) REFERENCES `users` (`id`),
  CONSTRAINT `spare_part_movements_ibfk_3` FOREIGN KEY (`work_order_id`) REFERENCES `work_orders` (`id`),
  CONSTRAINT `spare_part_movements_ibfk_4` FOREIGN KEY (`preventive_execution_log_id`) REFERENCES `preventive_execution_log` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `spare_part_movements`
--

LOCK TABLES `spare_part_movements` WRITE;
/*!40000 ALTER TABLE `spare_part_movements` DISABLE KEYS */;
/*!40000 ALTER TABLE `spare_part_movements` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `spare_parts`
--

DROP TABLE IF EXISTS `spare_parts`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `spare_parts` (
  `id` int NOT NULL AUTO_INCREMENT,
  `code` varchar(50) NOT NULL,
  `name` varchar(200) NOT NULL,
  `description` text,
  `item_type` enum('spare','consumable') DEFAULT NULL,
  `brand` varchar(100) DEFAULT NULL,
  `model` varchar(100) DEFAULT NULL,
  `serial_number` varchar(100) DEFAULT NULL,
  `supplier` varchar(200) DEFAULT NULL,
  `supplier_part_number` varchar(100) DEFAULT NULL,
  `category` varchar(50) DEFAULT NULL,
  `technical_data` json DEFAULT NULL,
  `unit` varchar(20) DEFAULT NULL,
  `criticality` enum('low','medium','high','critical') DEFAULT NULL,
  `purchase_url` varchar(500) DEFAULT NULL,
  `unit_price` decimal(20,10) DEFAULT NULL,
  `shipping_cost` decimal(20,10) DEFAULT NULL,
  `estimated_life_hours` int DEFAULT NULL,
  `estimated_life_years` decimal(5,2) DEFAULT NULL,
  `image_path` varchar(255) DEFAULT NULL,
  `barcode` varchar(100) DEFAULT NULL,
  `is_active` tinyint(1) DEFAULT NULL,
  `created_at` datetime DEFAULT NULL,
  `updated_at` datetime DEFAULT NULL,
  `barcode_image` varchar(255) DEFAULT NULL,
  `qr_image` varchar(255) DEFAULT NULL,
  `currency_code` varchar(3) DEFAULT NULL COMMENT 'Moneda original del monto (ISO 4217)',
  PRIMARY KEY (`id`),
  UNIQUE KEY `code` (`code`),
  KEY `currency_code` (`currency_code`),
  CONSTRAINT `spare_parts_ibfk_1` FOREIGN KEY (`currency_code`) REFERENCES `currencies` (`code`) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `spare_parts`
--

LOCK TABLES `spare_parts` WRITE;
/*!40000 ALTER TABLE `spare_parts` DISABLE KEYS */;
/*!40000 ALTER TABLE `spare_parts` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `standard_activities`
--

DROP TABLE IF EXISTS `standard_activities`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `standard_activities` (
  `id` int NOT NULL AUTO_INCREMENT,
  `name` varchar(200) NOT NULL,
  `category` varchar(50) DEFAULT NULL,
  `description` text,
  `instructions` text,
  `estimated_duration_min` int DEFAULT NULL,
  `requires_shutdown` tinyint(1) DEFAULT NULL,
  `requires_qualification` tinyint(1) DEFAULT NULL,
  `is_active` tinyint(1) DEFAULT NULL,
  `default_freq_type` varchar(20) DEFAULT NULL,
  `default_freq_value` int DEFAULT NULL,
  `default_responsible_role` varchar(20) DEFAULT NULL,
  `attached_docs` text,
  `created_at` datetime DEFAULT NULL,
  `updated_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `standard_activities`
--

LOCK TABLES `standard_activities` WRITE;
/*!40000 ALTER TABLE `standard_activities` DISABLE KEYS */;
/*!40000 ALTER TABLE `standard_activities` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `stock_alerts`
--

DROP TABLE IF EXISTS `stock_alerts`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `stock_alerts` (
  `id` int NOT NULL AUTO_INCREMENT,
  `spare_part_id` int NOT NULL,
  `warehouse` varchar(50) DEFAULT NULL,
  `alert_type` enum('low_stock','reorder','expired') NOT NULL,
  `triggered_at` datetime DEFAULT NULL,
  `resolved_at` datetime DEFAULT NULL,
  `resolved_by_id` int DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `spare_part_id` (`spare_part_id`),
  KEY `resolved_by_id` (`resolved_by_id`),
  CONSTRAINT `stock_alerts_ibfk_1` FOREIGN KEY (`spare_part_id`) REFERENCES `spare_parts` (`id`),
  CONSTRAINT `stock_alerts_ibfk_2` FOREIGN KEY (`resolved_by_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `stock_alerts`
--

LOCK TABLES `stock_alerts` WRITE;
/*!40000 ALTER TABLE `stock_alerts` DISABLE KEYS */;
/*!40000 ALTER TABLE `stock_alerts` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `systems`
--

DROP TABLE IF EXISTS `systems`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `systems` (
  `id` int NOT NULL AUTO_INCREMENT,
  `code` varchar(20) NOT NULL,
  `name` varchar(100) NOT NULL,
  `description` text,
  `location` varchar(100) DEFAULT NULL,
  `created_at` datetime DEFAULT NULL,
  `updated_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `code` (`code`)
) ENGINE=InnoDB AUTO_INCREMENT=4 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `systems`
--

LOCK TABLES `systems` WRITE;
/*!40000 ALTER TABLE `systems` DISABLE KEYS */;
INSERT INTO `systems` VALUES (1,'SIS-AIR-COM','SISTEMA DE AIRE COMPRIMIDO','Sistema de distribuci├│n de aire comprimido.',NULL,'2026-07-14 15:58:48','2026-07-14 15:58:48'),(2,'SIS-SMT','Sistema de ensamble SMT','Sistema de elementos pertenecientes a la linea de ensamble SMT',NULL,'2026-07-14 16:51:18','2026-07-14 16:51:18'),(3,'SIS-FIXTURE','Sistema de equipos tipo fixture','En este sistema est├ín los equipos desarrollados por el equipo integro del grupo BEA, los cuales son desarrollados de manera interna.',NULL,'2026-07-14 17:25:13','2026-07-14 17:25:13');
/*!40000 ALTER TABLE `systems` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `task_comments`
--

DROP TABLE IF EXISTS `task_comments`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `task_comments` (
  `id` int NOT NULL AUTO_INCREMENT,
  `task_id` int NOT NULL,
  `user_id` int NOT NULL,
  `comment` text NOT NULL,
  `created_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `task_id` (`task_id`),
  KEY `user_id` (`user_id`),
  CONSTRAINT `task_comments_ibfk_1` FOREIGN KEY (`task_id`) REFERENCES `minute_tasks` (`id`),
  CONSTRAINT `task_comments_ibfk_2` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `task_comments`
--

LOCK TABLES `task_comments` WRITE;
/*!40000 ALTER TABLE `task_comments` DISABLE KEYS */;
/*!40000 ALTER TABLE `task_comments` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `task_history`
--

DROP TABLE IF EXISTS `task_history`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `task_history` (
  `id` int NOT NULL AUTO_INCREMENT,
  `task_id` int NOT NULL,
  `user_id` int NOT NULL,
  `action` varchar(50) NOT NULL,
  `field_name` varchar(50) DEFAULT NULL,
  `old_value` text,
  `new_value` text,
  `created_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `task_id` (`task_id`),
  KEY `user_id` (`user_id`),
  CONSTRAINT `task_history_ibfk_1` FOREIGN KEY (`task_id`) REFERENCES `minute_tasks` (`id`),
  CONSTRAINT `task_history_ibfk_2` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `task_history`
--

LOCK TABLES `task_history` WRITE;
/*!40000 ALTER TABLE `task_history` DISABLE KEYS */;
/*!40000 ALTER TABLE `task_history` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `task_responsibles`
--

DROP TABLE IF EXISTS `task_responsibles`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `task_responsibles` (
  `id` int NOT NULL AUTO_INCREMENT,
  `task_id` int NOT NULL,
  `user_id` int NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `unique_task_user` (`task_id`,`user_id`),
  KEY `user_id` (`user_id`),
  CONSTRAINT `task_responsibles_ibfk_1` FOREIGN KEY (`task_id`) REFERENCES `minute_tasks` (`id`),
  CONSTRAINT `task_responsibles_ibfk_2` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `task_responsibles`
--

LOCK TABLES `task_responsibles` WRITE;
/*!40000 ALTER TABLE `task_responsibles` DISABLE KEYS */;
/*!40000 ALTER TABLE `task_responsibles` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `task_user_progress`
--

DROP TABLE IF EXISTS `task_user_progress`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `task_user_progress` (
  `id` int NOT NULL AUTO_INCREMENT,
  `task_id` int NOT NULL,
  `user_id` int NOT NULL,
  `completed` tinyint(1) DEFAULT NULL,
  `completed_at` datetime DEFAULT NULL,
  `progress_percent` int DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `unique_task_user_progress` (`task_id`,`user_id`),
  KEY `user_id` (`user_id`),
  CONSTRAINT `task_user_progress_ibfk_1` FOREIGN KEY (`task_id`) REFERENCES `minute_tasks` (`id`),
  CONSTRAINT `task_user_progress_ibfk_2` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `task_user_progress`
--

LOCK TABLES `task_user_progress` WRITE;
/*!40000 ALTER TABLE `task_user_progress` DISABLE KEYS */;
/*!40000 ALTER TABLE `task_user_progress` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `user_currency_preferences`
--

DROP TABLE IF EXISTS `user_currency_preferences`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `user_currency_preferences` (
  `id` int NOT NULL AUTO_INCREMENT,
  `user_id` int NOT NULL,
  `currency_id` int NOT NULL,
  `conversion_mode` enum('original','historical','current') DEFAULT NULL,
  `custom_decimal_separator` varchar(1) DEFAULT NULL,
  `custom_thousands_separator` varchar(1) DEFAULT NULL,
  `updated_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `user_id` (`user_id`),
  KEY `currency_id` (`currency_id`),
  CONSTRAINT `user_currency_preferences_ibfk_1` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`),
  CONSTRAINT `user_currency_preferences_ibfk_2` FOREIGN KEY (`currency_id`) REFERENCES `currencies` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `user_currency_preferences`
--

LOCK TABLES `user_currency_preferences` WRITE;
/*!40000 ALTER TABLE `user_currency_preferences` DISABLE KEYS */;
/*!40000 ALTER TABLE `user_currency_preferences` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `user_email_override`
--

DROP TABLE IF EXISTS `user_email_override`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `user_email_override` (
  `id` int NOT NULL AUTO_INCREMENT,
  `user_id` int NOT NULL,
  `alternative_email` varchar(120) NOT NULL,
  `created_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `user_id` (`user_id`),
  CONSTRAINT `user_email_override_ibfk_1` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `user_email_override`
--

LOCK TABLES `user_email_override` WRITE;
/*!40000 ALTER TABLE `user_email_override` DISABLE KEYS */;
/*!40000 ALTER TABLE `user_email_override` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `user_notification_preferences`
--

DROP TABLE IF EXISTS `user_notification_preferences`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `user_notification_preferences` (
  `id` int NOT NULL AUTO_INCREMENT,
  `user_id` int NOT NULL,
  `rule_id` int NOT NULL,
  `is_enabled` tinyint(1) DEFAULT NULL,
  `channel_in_app` tinyint(1) DEFAULT NULL,
  `channel_email` tinyint(1) DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `user_id` (`user_id`),
  KEY `rule_id` (`rule_id`),
  CONSTRAINT `user_notification_preferences_ibfk_1` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`),
  CONSTRAINT `user_notification_preferences_ibfk_2` FOREIGN KEY (`rule_id`) REFERENCES `notification_rules` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=26 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `user_notification_preferences`
--

LOCK TABLES `user_notification_preferences` WRITE;
/*!40000 ALTER TABLE `user_notification_preferences` DISABLE KEYS */;
INSERT INTO `user_notification_preferences` VALUES (1,1,1,1,1,1),(2,1,2,1,1,1),(3,1,3,1,1,1),(4,1,4,1,1,1),(5,1,5,1,1,1),(6,1,6,1,1,1),(7,1,7,1,1,1),(8,1,8,1,1,1),(9,1,9,1,1,1),(10,1,10,1,1,1),(11,1,11,1,1,1),(12,1,12,1,1,1),(13,1,13,1,1,1),(14,1,14,1,1,1),(15,1,15,1,1,1),(16,1,16,1,1,1),(17,1,17,1,1,1),(18,1,18,1,1,1),(19,1,19,1,1,1),(20,1,20,1,1,1),(21,1,21,1,1,1),(22,1,22,1,1,1),(23,1,23,1,1,1),(24,1,24,1,1,1),(25,1,25,1,1,1);
/*!40000 ALTER TABLE `user_notification_preferences` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `users`
--

DROP TABLE IF EXISTS `users`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `users` (
  `id` int NOT NULL AUTO_INCREMENT,
  `username` varchar(80) NOT NULL,
  `email` varchar(120) NOT NULL,
  `password_hash` varchar(200) NOT NULL,
  `role` varchar(20) DEFAULT NULL,
  `full_name` varchar(150) DEFAULT NULL COMMENT 'Nombre completo del usuario',
  `phone` varchar(20) DEFAULT NULL COMMENT 'Tel├®fono fijo',
  `mobile_phone` varchar(20) DEFAULT NULL COMMENT 'Tel├®fono m├│vil',
  `department` varchar(100) DEFAULT NULL COMMENT 'Departamento',
  `hire_date` date DEFAULT NULL COMMENT 'Fecha de ingreso a la empresa',
  `birth_date` date DEFAULT NULL COMMENT 'Fecha de nacimiento',
  `profile_picture` varchar(200) DEFAULT NULL COMMENT 'Ruta de la foto de perfil',
  `last_login` datetime DEFAULT NULL COMMENT '├Ültima fecha y hora de inicio de sesi├│n',
  `area` varchar(100) DEFAULT NULL COMMENT '├ürea o l├¡nea de producci├│n (texto libre)',
  `area_id` int DEFAULT NULL COMMENT '├ürea normalizada (jer├írquica)',
  `is_active` tinyint(1) DEFAULT NULL,
  `license_type` varchar(20) DEFAULT NULL COMMENT 'free / unlimited',
  `license_expires_at` datetime DEFAULT NULL COMMENT 'Fecha de expiraci├│n de la licencia ilimitada',
  `created_at` datetime DEFAULT NULL,
  `updated_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `username` (`username`),
  UNIQUE KEY `email` (`email`),
  KEY `area_id` (`area_id`),
  CONSTRAINT `users_ibfk_1` FOREIGN KEY (`area_id`) REFERENCES `areas` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `users`
--

LOCK TABLES `users` WRITE;
/*!40000 ALTER TABLE `users` DISABLE KEYS */;
INSERT INTO `users` VALUES (1,'admin','luis.macias@sistemabea.mx','scrypt:32768:8:1$wGOdWX2BjNW5JiDK$b39ae25f1e4f7d03c8ef9be4c785fb3eec43d082280a37043d25b9e46f57c77a3c367f42e77be41aa128e7e2c96d8dc558cd206978e08820066b5ef824a26b9f','admin','Luis Manuel Macias Pati├▒o',NULL,'3324393525','Producci├│n','2019-09-10',NULL,NULL,'2026-07-14 14:27:02','Mantenimiento',NULL,1,'free',NULL,'2026-07-14 14:20:39','2026-07-14 14:41:23');
/*!40000 ALTER TABLE `users` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `work_order_reports`
--

DROP TABLE IF EXISTS `work_order_reports`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `work_order_reports` (
  `id` int NOT NULL AUTO_INCREMENT,
  `work_order_id` int NOT NULL,
  `file_path` varchar(255) NOT NULL,
  `filename` varchar(255) NOT NULL,
  `file_size` int DEFAULT NULL,
  `created_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `work_order_id` (`work_order_id`),
  CONSTRAINT `work_order_reports_ibfk_1` FOREIGN KEY (`work_order_id`) REFERENCES `work_orders` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `work_order_reports`
--

LOCK TABLES `work_order_reports` WRITE;
/*!40000 ALTER TABLE `work_order_reports` DISABLE KEYS */;
/*!40000 ALTER TABLE `work_order_reports` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `work_orders`
--

DROP TABLE IF EXISTS `work_orders`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `work_orders` (
  `id` int NOT NULL AUTO_INCREMENT,
  `number` varchar(20) NOT NULL,
  `equipment_id` int DEFAULT NULL,
  `problem_description` text NOT NULL,
  `created_by_id` int DEFAULT NULL,
  `created_at` datetime DEFAULT NULL,
  `assigned_to_id` int DEFAULT NULL,
  `assigned_at` datetime DEFAULT NULL,
  `failure_type` varchar(50) DEFAULT NULL,
  `root_cause` text,
  `work_performed` text,
  `parts_used` text,
  `start_date` datetime DEFAULT NULL,
  `completion_date` datetime DEFAULT NULL,
  `resolution_summary` text,
  `downtime_hours` float DEFAULT NULL,
  `closed_by_id` int DEFAULT NULL,
  `closed_at` datetime DEFAULT NULL,
  `temporary_location` varchar(200) DEFAULT NULL,
  `temporary_description` varchar(200) DEFAULT NULL,
  `needs_equipment_registration` tinyint(1) DEFAULT NULL,
  `status` varchar(20) DEFAULT NULL,
  `email_sent` tinyint(1) DEFAULT NULL,
  `email_failed_at` datetime DEFAULT NULL,
  `work_type` varchar(20) DEFAULT NULL,
  `preventive_schedule_id` int DEFAULT NULL,
  `measurements` json DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `number` (`number`),
  KEY `equipment_id` (`equipment_id`),
  KEY `created_by_id` (`created_by_id`),
  KEY `assigned_to_id` (`assigned_to_id`),
  KEY `closed_by_id` (`closed_by_id`),
  KEY `preventive_schedule_id` (`preventive_schedule_id`),
  CONSTRAINT `work_orders_ibfk_1` FOREIGN KEY (`equipment_id`) REFERENCES `equipment` (`id`),
  CONSTRAINT `work_orders_ibfk_2` FOREIGN KEY (`created_by_id`) REFERENCES `users` (`id`),
  CONSTRAINT `work_orders_ibfk_3` FOREIGN KEY (`assigned_to_id`) REFERENCES `users` (`id`),
  CONSTRAINT `work_orders_ibfk_4` FOREIGN KEY (`closed_by_id`) REFERENCES `users` (`id`),
  CONSTRAINT `work_orders_ibfk_5` FOREIGN KEY (`preventive_schedule_id`) REFERENCES `preventive_schedules` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `work_orders`
--

LOCK TABLES `work_orders` WRITE;
/*!40000 ALTER TABLE `work_orders` DISABLE KEYS */;
/*!40000 ALTER TABLE `work_orders` ENABLE KEYS */;
UNLOCK TABLES;
/*!40103 SET TIME_ZONE=@OLD_TIME_ZONE */;

/*!40101 SET SQL_MODE=@OLD_SQL_MODE */;
/*!40014 SET FOREIGN_KEY_CHECKS=@OLD_FOREIGN_KEY_CHECKS */;
/*!40014 SET UNIQUE_CHECKS=@OLD_UNIQUE_CHECKS */;
/*!40101 SET CHARACTER_SET_CLIENT=@OLD_CHARACTER_SET_CLIENT */;
/*!40101 SET CHARACTER_SET_RESULTS=@OLD_CHARACTER_SET_RESULTS */;
/*!40101 SET COLLATION_CONNECTION=@OLD_COLLATION_CONNECTION */;
/*!40111 SET SQL_NOTES=@OLD_SQL_NOTES */;

-- Dump completed on 2026-07-14 17:32:32

