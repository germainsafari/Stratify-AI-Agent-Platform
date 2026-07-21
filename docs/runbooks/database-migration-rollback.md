# Database migration rollback

Stop new runs, drain workers, snapshot RDS/PostgreSQL, and confirm application
version compatibility. Apply the reviewed downgrade or restore procedure,
verify run/event/approval/audit integrity, then resume traffic gradually.

