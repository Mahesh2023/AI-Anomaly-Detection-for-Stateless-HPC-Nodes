#!/bin/bash
# FIO Storage I/O Benchmark for SLURM nodes
# Runs sequential read/write, random read/write, and mixed workloads
# Output format: key=value pairs within <<<SECTION>>> markers

echo "<<<BEGIN_NODE>>>"
echo "NODE=$(hostname)"

FIO_DIR="/tmp/fio_bench_$$"
mkdir -p "$FIO_DIR"

# Sequential Write
echo "<<<SECTION_SEQ_WRITE>>>"
fio --name=seq_write --directory="$FIO_DIR" --ioengine=libaio --direct=1 \
    --bs=1M --size=1G --numjobs=1 --rw=write --group_reporting \
    --output-format=terse --minimal 2>/dev/null | while IFS=';' read -ra F; do
    echo "bw_kbs=${F[6]}"
    echo "iops=${F[7]}"
    echo "lat_mean_us=${F[37]}"
done
if [ ${PIPESTATUS[0]} -ne 0 ]; then
    echo "error=fio_not_available"
fi

# Sequential Read
echo "<<<SECTION_SEQ_READ>>>"
fio --name=seq_read --directory="$FIO_DIR" --ioengine=libaio --direct=1 \
    --bs=1M --size=1G --numjobs=1 --rw=read --group_reporting \
    --output-format=terse --minimal 2>/dev/null | while IFS=';' read -ra F; do
    echo "bw_kbs=${F[6]}"
    echo "iops=${F[7]}"
    echo "lat_mean_us=${F[37]}"
done
if [ ${PIPESTATUS[0]} -ne 0 ]; then
    echo "error=fio_not_available"
fi

# Random 4K Write
echo "<<<SECTION_RAND_WRITE>>>"
fio --name=rand_write --directory="$FIO_DIR" --ioengine=libaio --direct=1 \
    --bs=4k --size=256M --numjobs=4 --rw=randwrite --group_reporting \
    --output-format=terse --minimal 2>/dev/null | while IFS=';' read -ra F; do
    echo "bw_kbs=${F[6]}"
    echo "iops=${F[7]}"
    echo "lat_mean_us=${F[37]}"
done
if [ ${PIPESTATUS[0]} -ne 0 ]; then
    echo "error=fio_not_available"
fi

# Random 4K Read
echo "<<<SECTION_RAND_READ>>>"
fio --name=rand_read --directory="$FIO_DIR" --ioengine=libaio --direct=1 \
    --bs=4k --size=256M --numjobs=4 --rw=randread --group_reporting \
    --output-format=terse --minimal 2>/dev/null | while IFS=';' read -ra F; do
    echo "bw_kbs=${F[6]}"
    echo "iops=${F[7]}"
    echo "lat_mean_us=${F[37]}"
done
if [ ${PIPESTATUS[0]} -ne 0 ]; then
    echo "error=fio_not_available"
fi

# Cleanup
rm -rf "$FIO_DIR"

echo "<<<END_NODE>>>"
