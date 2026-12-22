export default {experimental:{cpus:1}, async rewrites(){return [{source:'/api/:path*',destination:'http://api:8000/api/:path*'}]}}
